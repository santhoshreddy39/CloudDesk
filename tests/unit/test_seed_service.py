import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.database import create_database_engine, create_tables
from app.repositories import (
    CustomerRepository,
    SupportArticleRepository,
    TicketRepository,
)
from app.services.seed_service import bootstrap_demo_data, load_demo_records
from sqlalchemy.ext.asyncio import async_sessionmaker

from scripts.generate_seed_sql import render_seed_sql


class SeedServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.temporary_directory = TemporaryDirectory()
        database_path = Path(self.temporary_directory.name) / "nested" / "seed.db"
        self.engine = create_database_engine(
            f"sqlite+aiosqlite:///{database_path.as_posix()}"
        )
        await create_tables(self.engine)
        self.session_factory = async_sessionmaker(
            self.engine,
            expire_on_commit=False,
        )

    async def asyncTearDown(self) -> None:
        await self.engine.dispose()
        self.temporary_directory.cleanup()

    async def test_loads_expected_demo_fixture_counts_and_categories(self) -> None:
        records = load_demo_records()
        self.assertEqual(len(records["customers"]), 8)
        self.assertEqual(len(records["tickets"]), 13)
        self.assertEqual(len(records["ticket_messages"]), 13)
        self.assertEqual(len(records["support_articles"]), 15)
        self.assertEqual(
            {article["category"] for article in records["support_articles"]},
            {
                "account",
                "api_failure",
                "billing",
                "feature_request",
                "integration",
                "login_issue",
                "other",
                "security",
                "storage_quota",
                "workspace_permissions",
            },
        )

    async def test_bootstrap_is_transactional_and_idempotent(self) -> None:
        inserted = await bootstrap_demo_data(
            session_factory=self.session_factory,
            demo_mode=True,
        )
        self.assertEqual(inserted, 13)

        async with self.session_factory() as session:
            self.assertEqual(await CustomerRepository(session).count(), 8)
            self.assertEqual(await TicketRepository(session).count(), 13)
            self.assertEqual(await SupportArticleRepository(session).count(), 15)

        self.assertEqual(
            await bootstrap_demo_data(
                session_factory=self.session_factory,
                demo_mode=True,
            ),
            0,
        )
        async with self.session_factory() as session:
            self.assertEqual(await TicketRepository(session).count(), 13)

    async def test_non_demo_mode_does_not_read_or_write_seed_data(self) -> None:
        inserted = await bootstrap_demo_data(
            directory=Path(self.temporary_directory.name) / "missing",
            session_factory=self.session_factory,
            demo_mode=False,
        )
        self.assertEqual(inserted, 0)

        async with self.session_factory() as session:
            self.assertEqual(await CustomerRepository(session).count(), 0)

    async def test_partial_database_is_rejected_without_mixing_demo_records(self) -> None:
        async with self.session_factory() as session:
            await CustomerRepository(session).create(
                name="Existing Customer",
                email="existing@example.test",
            )
            await session.commit()

        with self.assertRaisesRegex(RuntimeError, "partially populated"):
            await bootstrap_demo_data(
                session_factory=self.session_factory,
                demo_mode=True,
            )

        async with self.session_factory() as session:
            self.assertEqual(await CustomerRepository(session).count(), 1)
            self.assertEqual(await TicketRepository(session).count(), 0)

    async def test_incomplete_fixture_is_not_mistaken_for_a_complete_seed(self) -> None:
        records = load_demo_records()
        await bootstrap_demo_data(
            session_factory=self.session_factory,
            demo_mode=True,
        )
        async with self.session_factory() as session:
            await SupportArticleRepository(session).delete(
                records["support_articles"][0]["id"]
            )
            await session.commit()

        with self.assertRaisesRegex(RuntimeError, "partially populated"):
            await bootstrap_demo_data(
                session_factory=self.session_factory,
                demo_mode=True,
            )

        async with self.session_factory() as session:
            self.assertEqual(await SupportArticleRepository(session).count(), 14)

    async def test_generated_sql_matches_committed_seed_file(self) -> None:
        seed_sql_path = Path(__file__).resolve().parents[2] / "database" / "seed.sql"
        expected = seed_sql_path.read_text(encoding="utf-8")
        generated = render_seed_sql(load_demo_records())
        self.assertEqual(generated, expected)

