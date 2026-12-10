import re
from pathlib import Path
from typing import TypedDict
from uuid import NAMESPACE_URL, uuid5

import yaml
from yaml import YAMLError

ARTICLE_CHUNK_SIZE = 900
ARTICLE_CHUNK_OVERLAP = 150
ARTICLE_FRONTMATTER = re.compile(
    r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)(.*)\Z",
    re.DOTALL,
)
MARKDOWN_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


class KnowledgeArticle(TypedDict):
    id: str
    slug: str
    title: str
    category: str
    tags: list[str]
    summary: str
    content: str
    source: str


class ArticleChunk(TypedDict):
    id: str
    article_id: str
    slug: str
    title: str
    category: str
    tags: list[str]
    summary: str
    heading: str
    content: str
    source: str


def load_article_files(
    directory: str | Path | None = None,
) -> list[KnowledgeArticle]:
    article_directory = (
        Path(directory)
        if directory is not None
        else Path(__file__).resolve().parents[1]
        / "sample_data"
        / "knowledge_base"
    ).resolve()
    article_paths = sorted(article_directory.glob("*.md"))
    if not article_paths:
        raise FileNotFoundError(f"No knowledge articles found in {article_directory}")

    source_root = article_directory.parent.parent
    articles: list[KnowledgeArticle] = []
    for article_path in article_paths:
        file_content = article_path.read_text(encoding="utf-8")
        match = ARTICLE_FRONTMATTER.match(file_content)
        if match is None:
            raise ValueError(f"Missing YAML front matter in {article_path}")
        try:
            metadata = yaml.safe_load(match.group(1))
        except YAMLError as error:
            raise ValueError(f"Invalid YAML front matter in {article_path}") from error
        if not isinstance(metadata, dict):
            raise TypeError(f"Expected YAML metadata in {article_path}")

        slug = metadata.get("slug")
        title = metadata.get("title")
        category = metadata.get("category")
        tags = metadata.get("tags")
        summary = metadata.get("summary")
        if not all(
            isinstance(value, str) and value.strip()
            for value in (slug, title, category, summary)
        ):
            raise ValueError(f"Article metadata is incomplete in {article_path}")
        if not isinstance(tags, list) or not all(
            isinstance(tag, str) for tag in tags
        ):
            raise ValueError(f"Article tags must be a list of strings in {article_path}")

        content = match.group(2).strip()
        if not content:
            raise ValueError(f"Article content is empty in {article_path}")
        articles.append(
            {
                "id": str(uuid5(NAMESPACE_URL, f"clouddesk:article:{slug}")),
                "slug": slug,
                "title": title,
                "category": category,
                "tags": tags,
                "summary": summary,
                "content": content,
                "source": article_path.relative_to(source_root).as_posix(),
            }
        )
    return articles


def chunk_article(
    article: KnowledgeArticle,
    *,
    chunk_size: int = ARTICLE_CHUNK_SIZE,
    overlap: int = ARTICLE_CHUNK_OVERLAP,
) -> list[ArticleChunk]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be between zero and chunk_size")

    chunks: list[ArticleChunk] = []
    for heading, section_content in _split_sections(article):
        start = 0
        while start < len(section_content):
            end = min(start + chunk_size, len(section_content))
            text = section_content[start:end].strip()
            if text:
                chunk_number = len(chunks)
                chunk_id = uuid5(
                    NAMESPACE_URL,
                    f"clouddesk:chunk:{article['slug']}:{chunk_number}",
                )
                chunks.append(
                    {
                        "id": str(chunk_id),
                        "article_id": article["id"],
                        "slug": article["slug"],
                        "title": article["title"],
                        "category": article["category"],
                        "tags": article["tags"],
                        "summary": article["summary"],
                        "heading": heading,
                        "content": f"{article['title']} - {heading}\n\n{text}",
                        "source": article["source"],
                    }
                )
            if end == len(section_content):
                break
            start = end - overlap
    return chunks


def _split_sections(article: KnowledgeArticle) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    heading = "Overview"
    lines: list[str] = []

    def append_section() -> None:
        section_content = "\n".join(lines).strip()
        if section_content:
            sections.append((heading, section_content))

    for line in article["content"].splitlines():
        match = MARKDOWN_HEADING.match(line)
        if match is None:
            lines.append(line)
            continue

        next_heading = match.group(2).strip()
        is_article_title = (
            len(match.group(1)) == 1
            and next_heading.casefold() == article["title"].casefold()
            and not any(existing_line.strip() for existing_line in lines)
        )
        if is_article_title:
            continue

        append_section()
        heading = next_heading
        lines = []

    append_section()
    return sections
