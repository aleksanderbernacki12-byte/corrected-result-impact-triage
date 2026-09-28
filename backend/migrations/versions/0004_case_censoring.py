"""Censoring sign for original values reported as a limit, e.g. <2.0."""

import sqlalchemy as sa
from alembic import op

revision = "0004_case_censoring"
down_revision = "0003_users_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("historical_cases") as batch:
        batch.add_column(sa.Column("censoring", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("historical_cases") as batch:
        batch.drop_column("censoring")
