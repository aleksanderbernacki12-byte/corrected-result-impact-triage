"""Censoring sign for original values reported as a limit, e.g. <2.0."""

import sqlalchemy as sa
from alembic import op

revision = "0004_case_censoring"
down_revision = "0003_users_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A demo volume built by create_all() at the current ORM state (Task 1's
    # HistoricalCaseORM already has this column) may already have it.
    existing_columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("historical_cases")}
    if "censoring" not in existing_columns:
        with op.batch_alter_table("historical_cases") as batch:
            batch.add_column(sa.Column("censoring", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("historical_cases") as batch:
        batch.drop_column("censoring")
