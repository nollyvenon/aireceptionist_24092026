"""Seed the browser (Playwright) test database with one workspace and one user per role.

Run from the backend folder with DATABASE_URL pointing at a disposable database.
Every table is emptied first, so the database must not hold data you want to keep.
Prints the seeded accounts as JSON on stdout for the browser tests to read.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from uuid import uuid4

# Make the `app` package importable when the script is run from any folder.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine, text  # noqa: E402  (must follow the sys.path insert above)
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.database import Base  # noqa: E402
from app.models.models import PlanEnum, RoleEnum, Tenant, TenantEnum, User  # noqa: E402
from app.security.security import hash_password  # noqa: E402

PASSWORD = "E2e-Password-123"
# Only dedicated test databases may be emptied: the name must start with voicedesk_e2e or voicedesk_test.
DISPOSABLE_DATABASE = re.compile(r"^voicedesk_(e2e|test)[a-z0-9_]*$")
SLUG = "e2e-workspace"
ROLES = {
    "owner": RoleEnum.TENANT_OWNER,
    "receptionist": RoleEnum.RECEPTIONIST,
    "viewer": RoleEnum.VIEWER,
}


def _sync_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1).replace("postgresql+asyncpg://", "postgresql://", 1)


def main() -> None:
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        sys.exit("DATABASE_URL must be set")
    database = make_url(_sync_url(url)).database or ""
    if not DISPOSABLE_DATABASE.match(database):
        sys.exit(f"Refusing to empty database '{database}'. Use a dedicated database named voicedesk_e2e or voicedesk_test*.")
    engine = create_engine(_sync_url(url), future=True)

    tables = [table.name for table in reversed(Base.metadata.sorted_tables)]
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))

    accounts: dict[str, dict[str, str]] = {}
    with Session(engine) as session:
        tenant = Tenant(
            name="E2E Workspace Ltd",
            slug=SLUG,
            email=f"owner@{SLUG}.example.com",
            type=TenantEnum.SMALL_BUSINESS,
            plan=PlanEnum.STARTER,
        )
        session.add(tenant)
        session.flush()

        for label, role in ROLES.items():
            email = f"{label}@{SLUG}.example.com"
            session.add(
                User(
                    id=uuid4(),
                    tenant_id=tenant.id,
                    email=email,
                    password_hash=hash_password(PASSWORD),
                    first_name=label.capitalize(),
                    last_name="E2E",
                    role=role,
                    email_verified=True,
                    is_active=True,
                )
            )
            accounts[label] = {"email": email, "password": PASSWORD, "role": role}
        session.commit()

    print(json.dumps(accounts))


if __name__ == "__main__":
    main()
