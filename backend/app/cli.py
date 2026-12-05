"""Operator commands for the platform console. Run from the backend folder:

    python -m app.cli grant-platform-admin --email admin@example.com
    python -m app.cli revoke-platform-admin --email admin@example.com --role manager

The commands act on the database named by DATABASE_URL, write a platform audit row, and exit non-zero on failure.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import settings
from app.security.permissions import INVITABLE_ROLES
from app.services.platform_admins import (
    PlatformAdminError,
    grant_platform_admin,
    revoke_platform_admin,
)


def _async_database_url() -> str:
    return settings.DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)


async def _run(command: str, email: str, role: str | None) -> int:
    # A private engine with no pooling: the CLI runs its own event loop and must not share connections.
    engine = create_async_engine(_async_database_url(), poolclass=NullPool)
    session_factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
    )
    try:
        async with session_factory() as db:
            if command == "grant-platform-admin":
                user, changed = await grant_platform_admin(db, email=email)
                if changed:
                    print(f"Granted platform admin to {user.email}.")
                else:
                    print(f"{user.email} is already a platform admin. Nothing changed.")
                if settings.PLATFORM_ADMIN_REQUIRE_MFA and not user.two_factor_enabled:
                    print(
                        "Warning: two-factor authentication is off for this account. "
                        "The platform console will refuse it until the user turns it on."
                    )
            else:
                user = await revoke_platform_admin(db, email=email, role=role or "")
                print(f"Revoked platform admin from {user.email}. Their role is now {role}, and their sessions ended.")
        return 0
    except PlatformAdminError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="VoiceDesk AI operator commands.")
    commands = parser.add_subparsers(dest="command", required=True)

    grant = commands.add_parser("grant-platform-admin", help="Make an existing user a platform admin.")
    grant.add_argument("--email", required=True, help="Email address of an existing user.")

    revoke = commands.add_parser("revoke-platform-admin", help="Remove platform admin access from a user.")
    revoke.add_argument("--email", required=True, help="Email address of the platform admin.")
    revoke.add_argument(
        "--role",
        required=True,
        choices=INVITABLE_ROLES,
        help="The tenant role the user keeps after their platform access is removed.",
    )

    args = parser.parse_args(argv)
    return asyncio.run(_run(args.command, args.email, getattr(args, "role", None)))


if __name__ == "__main__":  # pragma: no cover - operator entry point
    sys.exit(main())
