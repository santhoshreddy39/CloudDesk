import json
import re
from collections.abc import Sequence
from typing import Any, Literal, Protocol, TypedDict

from app.core.redis import create_redis_client
from rank_bm25 import BM25Okapi
from redis.asyncio import Redis

from rag.chunking import ArticleChunk
from rag.vector_store import VectorSearchResult, VectorStoreService

RetrievalMode = Literal["hybrid", "semantic", "keyword"]
RRF_K = 60
CACHE_TTL_SECONDS = 300
CANDIDATE_MULTIPLIER = 4
MIN_CANDIDATES = 20
CATEGORY_MATCH_BONUS = 0.02
TITLE_OVERLAP_BONUS = 0.01
TOKEN_PATTERN = re.compile(r"\w+", re.UNICODE)


class Evidence(TypedDict):
    id: str
    title: str
    source: str
    snippet: str
    score: float
    url: str
    article_id: str


class Reranker(Protocol):
    async def rerank(
        self,
        query: str,
        candidates: Sequence[VectorSearchResult],
    ) -> Sequence[str]: ...


class HybridRetriever:
    def __init__(
        self,
        chunks: Sequence[ArticleChunk],
        vector_store: VectorStoreService,
        *,
        cache: Redis | None = None,
        reranker: Reranker | None = None,
    ) -> None:
        self._set_chunks(chunks)
        self._vector_store = vector_store
        self._cache = cache if cache is not None else create_redis_client()
        self._reranker = reranker

    async def replace_chunks(self, chunks: Sequence[ArticleChunk]) -> None:
        self._set_chunks(chunks)
        async for cache_key in self._cache.scan_iter(match="rag:*"):
            await self._cache.delete(cache_key)

    async def aclose(self) -> None:
        await self._cache.aclose()

    async def retrieve(
        self,
        query: str,
        *,
        mode: RetrievalMode = "hybrid",
        category: str | None = None,
        top_k: int = 5,
    ) -> list[Evidence]:
        normalized_query = query.strip()
        if not normalized_query:
            raise ValueError("query must not be empty")
        if mode not in {"hybrid", "semantic", "keyword"}:
            raise ValueError(f"Unsupported retrieval mode: {mode}")
        if top_k <= 0:
            raise ValueError("top_k must be greater than zero")

        cache_key = self._cache_key(normalized_query, mode, category, top_k)
        cached = await self._cache.get(cache_key)
        if cached is not None:
            return _decode_cached_evidence(cached)

        candidate_limit = max(top_k * CANDIDATE_MULTIPLIER, MIN_CANDIDATES)
        semantic_hits: list[VectorSearchResult] = []
        keyword_hits: list[VectorSearchResult] = []
        if mode in {"hybrid", "semantic"}:
            semantic_hits = [
                hit
                for hit in await self._vector_store.search(
                    normalized_query,
                    limit=candidate_limit,
                    category=category,
                )
                if _matches_category(hit, category)
            ]
        if mode in {"hybrid", "keyword"}:
            keyword_hits = self._keyword_search(
                normalized_query,
                limit=candidate_limit,
                category=category,
            )

        if mode == "hybrid":
            candidates = _reciprocal_rank_fusion(semantic_hits, keyword_hits)
        elif mode == "semantic":
            candidates = semantic_hits
        else:
            candidates = keyword_hits

        candidates = _heuristic_rerank(candidates, normalized_query, category)
        if self._reranker is not None and candidates:
            candidates = await _apply_reranker(
                self._reranker,
                normalized_query,
                candidates,
            )

        evidence = _unique_article_evidence(candidates, top_k)
        await self._cache.set(
            cache_key,
            json.dumps(evidence),
            ex=CACHE_TTL_SECONDS,
        )
        return evidence

    def _keyword_search(
        self,
        query: str,
        *,
        limit: int,
        category: str | None,
    ) -> list[VectorSearchResult]:
        query_tokens = _tokenize(query)
        if self._bm25 is None or not query_tokens:
            return []

        scores = self._bm25.get_scores(query_tokens)
        matches = [
            (self._chunks[index], float(score))
            for index, score in enumerate(scores)
            if score > 0
            and (
                category is None
                or self._chunks[index]["category"] == category
            )
        ]
        matches.sort(key=lambda match: (-match[1], match[0]["id"]))
        return [
            {
                "id": chunk["id"],
                "content": chunk["content"],
                "metadata": _chunk_metadata(chunk),
                "score": score,
            }
            for chunk, score in matches[:limit]
        ]

    def _set_chunks(self, chunks: Sequence[ArticleChunk]) -> None:
        self._chunks = list(chunks)
        tokenized_chunks = [_tokenize(chunk["content"]) for chunk in self._chunks]
        self._bm25 = BM25Okapi(tokenized_chunks) if tokenized_chunks else None

    @staticmethod
    def _cache_key(
        query: str,
        mode: RetrievalMode,
        category: str | None,
        top_k: int,
    ) -> str:
        return f"rag:{mode}:{category or 'all'}:{top_k}:{query}"


def _tokenize(text: str) -> list[str]:
    return TOKEN_PATTERN.findall(text.casefold())


def _chunk_metadata(chunk: ArticleChunk) -> dict[str, Any]:
    return {
        key: value
        for key, value in chunk.items()
        if key not in {"id", "content"}
    }


def _matches_category(
    hit: VectorSearchResult,
    category: str | None,
) -> bool:
    return (
        category is None
        or hit["metadata"].get("category") == category
    )


def _reciprocal_rank_fusion(
    semantic_hits: Sequence[VectorSearchResult],
    keyword_hits: Sequence[VectorSearchResult],
) -> list[VectorSearchResult]:
    fused: dict[str, VectorSearchResult] = {}
    for ranked_hits in (semantic_hits, keyword_hits):
        for rank, hit in enumerate(ranked_hits, start=1):
            reciprocal_score = 1.0 / (RRF_K + rank)
            existing = fused.get(hit["id"])
            if existing is None:
                fused[hit["id"]] = {
                    **hit,
                    "score": reciprocal_score,
                }
            else:
                existing["score"] += reciprocal_score
    return sorted(fused.values(), key=lambda hit: (-hit["score"], hit["id"]))


def _heuristic_rerank(
    candidates: Sequence[VectorSearchResult],
    query: str,
    preferred_category: str | None,
) -> list[VectorSearchResult]:
    query_tokens = set(_tokenize(query))
    reranked: list[VectorSearchResult] = []
    for candidate in candidates:
        metadata = candidate["metadata"]
        title_tokens = set(_tokenize(str(metadata.get("title", ""))))
        category_value = str(metadata.get("category", ""))
        category_tokens = set(_tokenize(category_value.replace("_", " ")))
        category_match = (
            category_value == preferred_category
            if preferred_category is not None
            else bool(query_tokens & category_tokens)
        )
        title_overlap = (
            len(query_tokens & title_tokens) / len(query_tokens)
            if query_tokens
            else 0.0
        )
        score = candidate["score"]
        score += CATEGORY_MATCH_BONUS if category_match else 0.0
        score += TITLE_OVERLAP_BONUS * title_overlap
        reranked.append({**candidate, "score": score})
    return sorted(reranked, key=lambda hit: (-hit["score"], hit["id"]))


async def _apply_reranker(
    reranker: Reranker,
    query: str,
    candidates: list[VectorSearchResult],
) -> list[VectorSearchResult]:
    candidates_by_id = {candidate["id"]: candidate for candidate in candidates}
    ordered_ids = await reranker.rerank(query, candidates)
    if any(candidate_id not in candidates_by_id for candidate_id in ordered_ids):
        raise ValueError("Reranker returned an unknown document id")

    seen: set[str] = set()
    reranked: list[VectorSearchResult] = []
    for candidate_id in ordered_ids:
        if candidate_id not in seen:
            reranked.append(candidates_by_id[candidate_id])
            seen.add(candidate_id)
    reranked.extend(
        candidate
        for candidate in candidates
        if candidate["id"] not in seen
    )
    return reranked


def _unique_article_evidence(
    candidates: Sequence[VectorSearchResult],
    top_k: int,
) -> list[Evidence]:
    evidence: list[Evidence] = []
    seen_articles: set[str] = set()
    for candidate in candidates:
        metadata = candidate["metadata"]
        article_id = metadata.get("article_id")
        slug = metadata.get("slug")
        title = metadata.get("title")
        heading = metadata.get("heading")
        if not all(
            isinstance(value, str) and value
            for value in (article_id, slug, title, heading)
        ):
            raise ValueError("Retrieved chunk is missing citation metadata")
        if article_id in seen_articles:
            continue
        seen_articles.add(article_id)
        section = re.sub(r"[^a-z0-9]+", "-", heading.casefold()).strip("-")
        evidence.append(
            {
                "id": candidate["id"],
                "title": title,
                "source": f"kb://{slug}#{section or 'overview'}",
                "snippet": candidate["content"],
                "score": candidate["score"],
                "url": f"/knowledge/{article_id}",
                "article_id": article_id,
            }
        )
        if len(evidence) == top_k:
            break
    return evidence


def _decode_cached_evidence(raw: str | bytes) -> list[Evidence]:
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError("Retrieval cache contains invalid JSON") from error
    if not isinstance(payload, list):
        raise TypeError("Retrieval cache must contain an evidence list")

    required_keys = {"id", "title", "source", "snippet", "score", "url", "article_id"}
    evidence: list[Evidence] = []
    for item in payload:
        if not isinstance(item, dict) or not required_keys.issubset(item):
            raise ValueError("Retrieval cache contains invalid evidence")
        if not all(
            isinstance(item[key], str)
            for key in ("id", "title", "source", "snippet", "url", "article_id")
        ) or not isinstance(item["score"], (int, float)):
            raise ValueError("Retrieval cache contains invalid evidence")
        evidence.append(
            {
                "id": item["id"],
                "title": item["title"],
                "source": item["source"],
                "snippet": item["snippet"],
                "score": float(item["score"]),
                "url": item["url"],
                "article_id": item["article_id"],
            }
        )
    return evidence
