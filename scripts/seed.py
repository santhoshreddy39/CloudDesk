import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings
from app.core.database import create_tables, dispose_engine, engine
from app.services.seed_service import bootstrap_demo_data


async def seed() -> int:
    settings = get_settings()
    if not settings.demo_mode:
        raise RuntimeError("Set DEMO_MODE=true before loading demo data")

    try:
        if engine.dialect.name == "sqlite":
            await create_tables()
        return await bootstrap_demo_data()
    finally:
        await dispose_engine()


def main() -> None:
    seeded_tickets = asyncio.run(seed())
    if seeded_tickets:
        print(f"Seeded {seeded_tickets} demo tickets.")
    else:
        print("Demo data already exists; no changes made.")


if __name__ == "__main__":
    main()
