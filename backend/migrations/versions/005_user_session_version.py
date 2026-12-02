"""Session version on users, so logout can end every token a user holds.

Existing users start at version 0. Tokens issued before this change carry no version
claim and are read as version 0, so they keep working until the user logs out.

Revision ID: 005
Revises: 004
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers
revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("users", "token_version")
