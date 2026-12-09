import json
import logging
import re
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid5

import yaml
from app.core.config import get_settings
from app.core.database import AsyncSessionFactory
from app.repositories import (
    ApprovalRequestRepository,
    AuditLogRepository,
    BaseRepository,
    CustomerMemoryRepository,
    CustomerRepository,
    EscalationRepository,
    IncidentRepository,
    ProductRepository,
    ProfileRepository,
    ResolutionActionRepository,
    SubscriptionRepository,
    SupportArticleRepository,
    TicketMessageRepository,
    TicketRepository,
    WorkflowEventRepository,
    WorkflowRunRepository,
    WorkspaceRepository,
)
from app.schemas.common import Category
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from yaml import YAMLError

logger = logging.getLogger(__name__)
REPOSITORIES: dict[str, type[BaseRepository[Any]]] = {
    "profiles": ProfileRepository,
    "customers": CustomerRepository,
    "subscriptions": SubscriptionRepository,
    "workspaces": WorkspaceRepository,
    "products": ProductRepository,
    "tickets": TicketRepository,
    "ticket_messages": TicketMessageRepository,
    "support_articles": SupportArticleRepository,
    "incidents": IncidentRepository,
    "workflow_runs": WorkflowRunRepository,
    "workflow_events": WorkflowEventRepository,
    "resolution_actions": ResolutionActionRepository,
    "approval_requests": ApprovalRequestRepository,
    "escalations": EscalationRepository,
    "customer_memory": CustomerMemoryRepository,
    "audit_logs": AuditLogRepository,
}
SAMPLE_JSON_FILES = (
    "profiles.json",
    "customers.json",
    "subscriptions.json",
    "workspaces.json",
    "products.json",
    "incidents.json",
    "tickets.json",
    "ticket_messages.json",
)
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
ARTICLE_FRONTMATTER = re.compile(
    r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)(.*)\Z",
    re.DOTALL,
)

DemoRecords = dict[str, list[dict[str, Any]]]


def _sample_directory(directory: str | Path | None) -> Path:
    value = get_settings().sample_data_dir if directory is None else directory
    sample_path = Path(value)
    if not sample_path.is_absolute():
        sample_path = REPOSITORY_ROOT / sample_path
    return sample_path


def _load_json_records(
    path: Path,
    *,
    validate_ticket_categories: bool = False,
) -> list[dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON in sample data file: {path}") from error

    if not isinstance(payload, list) or not all(
        isinstance(record, dict) for record in payload
    ):
        raise ValueError(f"Expected a JSON array of objects in sample data file: {path}")

    for index, record in enumerate(payload):
        record_id = record.get("id")
        if not isinstance(record_id, str):
            raise TypeError(f"Sample record {index} in {path} has no string id")
        try:
            UUID(record_id)
        except ValueError as error:
            raise ValueError(
                f"Sample record {index} in {path} has an invalid UUID id"
            ) from error
        if validate_ticket_categories and "category" in record:
            try:
                Category(record["category"])
            except ValueError as error:
                raise ValueError(
                    f"Sample record {index} in {path} has an unknown category"
                ) from error
    return payload


def _load_articles(sample_path: Path) -> list[dict[str, Any]]:
    article_directory = sample_path / "knowledge_base"
    article_paths = sorted(article_directory.glob("*.md"))
    if not article_paths:
        raise FileNotFoundError(f"No knowledge articles found in {article_directory}")

    articles: list[dict[str, Any]] = []
    for article_path in article_paths:
        content = article_path.read_text(encoding="utf-8")
        match = ARTICLE_FRONTMATTER.match(content)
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
        try:
            category_value = Category(category).value
        except ValueError as error:
            raise ValueError(
                f"Article has an unknown category in {article_path}"
            ) from error

        body = match.group(2).strip()
        if not body:
            raise ValueError(f"Article content is empty in {article_path}")
        relative_source = article_path.relative_to(sample_path.parent).as_posix()
        articles.append(
            {
                "id": str(uuid5(NAMESPACE_URL, f"clouddesk:article:{slug}")),
                "slug": slug,
                "title": title,
                "category": category_value,
                "tags": tags,
                "summary": summary,
                "content": body,
                "source": relative_source,
            }
        )
    return articles


def load_demo_records(directory: str | Path | None = None) -> DemoRecords:
    sample_path = _sample_directory(directory)
    records: DemoRecords = {}
    for file_name in SAMPLE_JSON_FILES:
        table_name = file_name.removesuffix(".json")
        records[table_name] = _load_json_records(
            sample_path / file_name,
            validate_ticket_categories=table_name == "tickets",
        )
    records["support_articles"] = _load_articles(sample_path)
    return records


async def bootstrap_demo_data(
    *,
    directory: str | Path | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    demo_mode: bool | None = None,
) -> int:
    enabled = get_settings().demo_mode if demo_mode is None else demo_mode
    if not enabled:
        return 0

    records = load_demo_records(directory)
    factory = AsyncSessionFactory if session_factory is None else session_factory
    async with factory() as session, session.begin():
        table_counts: dict[str, int] = {}
        for table_name, repository_type in REPOSITORIES.items():
            table_counts[table_name] = await repository_type(session).count()

        if any(table_counts.values()):
            fixture_rows_exist = True
            for table_name, rows in records.items():
                repository = REPOSITORIES[table_name](session)
                for row in rows:
                    if await repository.get(row["id"]) is None:
                        fixture_rows_exist = False
                        break
                if not fixture_rows_exist:
                    break
            if fixture_rows_exist:
                logger.info("Demo data already exists; skipping bootstrap")
                return 0
            populated_tables = ", ".join(
                table_name
                for table_name, count in table_counts.items()
                if count
            )
            raise RuntimeError(
                "Cannot bootstrap demo data into a partially populated database "
                f"(existing tables: {populated_tables})"
            )

        for table_name, rows in records.items():
            repository_type = REPOSITORIES[table_name]
            repository = repository_type(session)
            for row in rows:
                await repository.create(**row)
    return len(records["tickets"])
