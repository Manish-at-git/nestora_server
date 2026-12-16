"""Seed Security's Delivery, Vehicle Search, and Staff Entry permissions."""

import asyncio

from app.core.config import get_settings
from app.db.session import close_database, session_factory
from app.seed import seed_security_gate_features_and_permissions


async def main() -> None:
    settings = get_settings()
    if settings.environment == "production":
        raise RuntimeError(
            "Refusing to run the security gate permission seed in production. "
            "Apply the reviewed Alembic migration instead."
        )

    try:
        async with session_factory() as session:
            async with session.begin():
                await seed_security_gate_features_and_permissions(session)
        print("Seeded Security Delivery, Vehicle Search, and Staff Entry permissions.")
    finally:
        await close_database()


if __name__ == "__main__":
    asyncio.run(main())
