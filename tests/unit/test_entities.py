import unittest

from app.models.entities import Base, Profile
from app.schemas.common import Category
from sqlalchemy import JSON, String, create_engine, inspect
from sqlalchemy.orm import Session


class EntityTests(unittest.TestCase):
    def test_category_enum_has_the_api_contract_values(self) -> None:
        self.assertEqual(
            {category.value for category in Category},
            {
                "login_issue",
                "billing",
                "api_failure",
                "workspace_permissions",
                "storage_quota",
                "integration",
                "feature_request",
                "account",
                "security",
                "other",
            },
        )
        with self.assertRaises(ValueError):
            Category("unknown")

    def test_models_create_all_contract_tables_on_sqlite(self) -> None:
        expected_tables = {
            "profiles",
            "customers",
            "subscriptions",
            "workspaces",
            "products",
            "tickets",
            "ticket_messages",
            "support_articles",
            "incidents",
            "workflow_runs",
            "workflow_events",
            "resolution_actions",
            "approval_requests",
            "escalations",
            "customer_memory",
            "audit_logs",
        }
        engine = create_engine("sqlite:///:memory:")
        try:
            Base.metadata.create_all(engine)
            self.assertEqual(set(Base.metadata.tables), expected_tables)
            with engine.connect() as connection:
                self.assertEqual(set(inspect(connection).get_table_names()), expected_tables)
        finally:
            engine.dispose()

    def test_ids_are_portable_strings_and_structured_fields_use_json(self) -> None:
        for table in Base.metadata.tables.values():
            id_column = table.c.id
            self.assertIsInstance(id_column.type, String)
            self.assertEqual(id_column.type.length, 36)

        self.assertIsInstance(Base.metadata.tables["tickets"].c.tags.type, JSON)
        self.assertIsInstance(
            Base.metadata.tables["workflow_runs"].c.state.type,
            JSON,
        )
        self.assertIsInstance(
            Base.metadata.tables["workflow_events"].c.payload.type,
            JSON,
        )

    def test_insert_generates_a_string_uuid_primary_key(self) -> None:
        engine = create_engine("sqlite:///:memory:")
        try:
            Base.metadata.create_all(engine)
            with Session(engine) as session:
                profile = Profile(email="agent@example.test", full_name="Demo Agent")
                session.add(profile)
                session.flush()
                self.assertEqual(len(profile.id), 36)
                self.assertEqual(session.get(Profile, profile.id), profile)
        finally:
            engine.dispose()
