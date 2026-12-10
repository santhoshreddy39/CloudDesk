import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from rag.chunking import chunk_article, load_article_files


class ArticleLoadingTests(unittest.TestCase):
    def test_loads_all_articles_with_metadata_and_stable_sources(self) -> None:
        articles = load_article_files()

        self.assertEqual(len(articles), 15)
        article = next(item for item in articles if item["slug"] == "mfa-account-recovery")
        self.assertEqual(article["category"], "login_issue")
        self.assertEqual(article["source"], "sample_data/knowledge_base/mfa-account-recovery.md")
        chunks = [chunk for item in articles for chunk in chunk_article(item)]
        self.assertEqual(
            {chunk["article_id"] for chunk in chunks},
            {item["id"] for item in articles},
        )
        self.assertEqual(
            article["id"],
            next(
                item["id"]
                for item in load_article_files()
                if item["slug"] == "mfa-account-recovery"
            ),
        )

    def test_rejects_articles_without_front_matter(self) -> None:
        with TemporaryDirectory() as temporary_directory:
            article_path = Path(temporary_directory) / "missing-frontmatter.md"
            article_path.write_text("# Article\nContent", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "Missing YAML front matter"):
                load_article_files(temporary_directory)


class ArticleChunkingTests(unittest.TestCase):
    def test_splits_by_heading_and_prefixes_each_chunk(self) -> None:
        article = {
            "id": "article-id",
            "slug": "account-help",
            "title": "Account help",
            "category": "account",
            "tags": ["account"],
            "summary": "Account support.",
            "content": (
                "# Account help\n\n"
                "## Sign in\n\nUse the sign-in page.\n\n"
                "## Recover access\n\nFollow the recovery process."
            ),
            "source": "sample_data/knowledge_base/account-help.md",
        }

        chunks = chunk_article(article)

        self.assertEqual([chunk["heading"] for chunk in chunks], ["Sign in", "Recover access"])
        self.assertTrue(chunks[0]["content"].startswith("Account help - Sign in\n\n"))
        self.assertIn("Use the sign-in page.", chunks[0]["content"])
        self.assertIn("Follow the recovery process.", chunks[1]["content"])
        self.assertEqual(chunks[0]["article_id"], "article-id")

    def test_uses_900_character_windows_with_150_character_overlap(self) -> None:
        article = {
            "id": "article-id",
            "slug": "long-article",
            "title": "Long article",
            "category": "other",
            "tags": [],
            "summary": "Long content.",
            "content": "x" * 2000,
            "source": "long-article.md",
        }

        chunks = chunk_article(article)
        content_prefix = "Long article - Overview\n\n"
        chunk_texts = [chunk["content"][len(content_prefix) :] for chunk in chunks]

        self.assertEqual([len(text) for text in chunk_texts], [900, 900, 500])
        self.assertEqual(chunk_texts[0][-150:], chunk_texts[1][:150])
        self.assertEqual(chunk_texts[1][-150:], chunk_texts[2][:150])

    def test_rejects_invalid_chunk_windows(self) -> None:
        article = {
            "id": "article-id",
            "slug": "article",
            "title": "Article",
            "category": "other",
            "tags": [],
            "summary": "Summary.",
            "content": "Text.",
            "source": "article.md",
        }

        with self.assertRaisesRegex(ValueError, "chunk_size"):
            chunk_article(article, chunk_size=0)
        with self.assertRaisesRegex(ValueError, "overlap"):
            chunk_article(article, chunk_size=10, overlap=10)
