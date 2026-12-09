import re
import unittest
from pathlib import Path

from app.models.entities import Base
from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, Numeric, String, Text

ROOT = Path(__file__).resolve().parents[2]
TABLE_PATTERN = re.compile(
    r"CREATE TABLE public\.([a-z_]+)\s*\((.*?)\n\);",
    re.DOTALL | re.IGNORECASE,
)
COLUMN_PATTERN = re.compile(
    r"^\s*([a-z_][a-z0-9_]*)\s+"
    r"(VARCHAR\(\d+\)|NUMERIC\(\d+,\s*\d+\)|TIMESTAMP WITH TIME ZONE|"
    r"TEXT|JSON|BOOLEAN|INTEGER|FLOAT)(?=\s|,|$)",
    re.MULTILINE | re.IGNORECASE,
)


def _sql_type_name(column_type: object) -> str:
    if isinstance(column_type, Text):
        return "TEXT"
    if isinstance(column_type, String):
        return f"VARCHAR({column_type.length})"
    if isinstance(column_type, Numeric):
        return f"NUMERIC({column_type.precision}, {column_type.scale})"
    if isinstance(column_type, DateTime):
        return "TIMESTAMP WITH TIME ZONE" if column_type.timezone else "TIMESTAMP"
    if isinstance(column_type, JSON):
        return "JSON"
    if isinstance(column_type, Boolean):
        return "BOOLEAN"
    if isinstance(column_type, Integer):
        return "INTEGER"
    if isinstance(column_type, Float):
        return "FLOAT"
    raise AssertionError(f"Unmapped SQLAlchemy column type: {column_type!r}")


def _schema_columns(sql: str) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    for table_name, definition in TABLE_PATTERN.findall(sql):
        result[table_name] = {
            column_name: " ".join(sql_type.upper().split())
            for column_name, sql_type in COLUMN_PATTERN.findall(definition)
        }
    return result


class SchemaParityTests(unittest.TestCase):
    def test_postgres_schema_matches_model_tables_columns_and_types(self) -> None:
        schema = (ROOT / "database" / "schema.sql").read_text(encoding="utf-8")
        actual = _schema_columns(schema)
        expected = {
            table_name: {
                column.name: _sql_type_name(column.type)
                for column in table.columns
            }
            for table_name, table in Base.metadata.tables.items()
        }

        self.assertEqual(set(actual), set(expected))
        for table_name, expected_columns in expected.items():
            with self.subTest(table=table_name):
                self.assertEqual(actual[table_name], expected_columns)

    def test_every_model_table_has_an_updated_at_trigger(self) -> None:
        schema = (ROOT / "database" / "schema.sql").read_text(encoding="utf-8")
        trigger_block = re.search(
            r"FOREACH table_name IN ARRAY ARRAY\[(.*?)\]",
            schema,
            re.DOTALL,
        )
        self.assertIsNotNone(trigger_block)
        trigger_tables = set(re.findall(r"'([a-z_]+)'", trigger_block.group(1)))
        self.assertEqual(trigger_tables, set(Base.metadata.tables))
        self.assertIn("NEW.updated_at = now();", schema)
        self.assertIn("CREATE TRIGGER %I BEFORE UPDATE", schema)
        self.assertIn("'set_' || table_name || '_updated_at'", schema)

    def test_rls_covers_every_table_and_keeps_writes_server_side(self) -> None:
        rls = (ROOT / "database" / "rls_policies.sql").read_text(encoding="utf-8")
        policy_block = re.search(
            r"FOREACH table_name IN ARRAY ARRAY\[(.*?)\]",
            rls,
            re.DOTALL,
        )
        self.assertIsNotNone(policy_block)
        policy_tables = set(re.findall(r"'([a-z_]+)'", policy_block.group(1)))
        self.assertEqual(policy_tables | {"profiles"}, set(Base.metadata.tables))
        self.assertIn("ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;", rls)
        self.assertIn("public.has_app_role(ARRAY['admin']::TEXT[])", rls)
        self.assertIn("FOR SELECT TO authenticated", rls)
        self.assertNotRegex(rls, r"(?i)\bFOR\s+(INSERT|UPDATE|DELETE|ALL)\b")

    def test_initial_migrations_are_present_and_ordered(self) -> None:
        migration_dir = ROOT / "database" / "migrations"
        self.assertTrue((migration_dir / "0001_initial_schema.sql").is_file())
        self.assertTrue((migration_dir / "0002_row_level_security.sql").is_file())
