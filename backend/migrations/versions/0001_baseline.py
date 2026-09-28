"""The four tables create_all() built before migrations existed."""

import sqlalchemy as sa
from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("analyte", sa.String(), nullable=False),
        sa.Column("instrument_id", sa.String(), nullable=False),
        sa.Column("method_id", sa.String(), nullable=True),
        sa.Column("affected_start", sa.DateTime(), nullable=False),
        sa.Column("affected_end", sa.DateTime(), nullable=False),
        sa.Column("correction", sa.JSON(), nullable=False),
        sa.Column("source_document", sa.String(), nullable=True),
        sa.Column("source_reference", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "historical_cases",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("incident_id", sa.String(), nullable=False),
        sa.Column("patient_ref", sa.String(), nullable=False),
        sa.Column("timestamp", sa.DateTime(), nullable=False),
        sa.Column("analyte", sa.String(), nullable=False),
        sa.Column("original_value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(), nullable=False),
        sa.Column("instrument_id", sa.String(), nullable=False),
        sa.Column("method_id", sa.String(), nullable=True),
        sa.Column("historical_rule_id", sa.String(), nullable=True),
        sa.Column("historical_output", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("id", "incident_id"),
    )
    op.create_index("ix_historical_cases_incident_id", "historical_cases", ["incident_id"])
    op.create_table(
        "historical_rules",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("valid_from", sa.DateTime(), nullable=False),
        sa.Column("valid_to", sa.DateTime(), nullable=True),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("source", sa.String(), nullable=True),
        sa.Column("unit", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "analysis_results",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("incident_id", sa.String(), nullable=False),
        sa.Column("case_id", sa.String(), nullable=False),
        sa.Column("historical_rule_id", sa.String(), nullable=True),
        sa.Column("correction_hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("witness", sa.JSON(), nullable=True),
        sa.Column("certificate", sa.JSON(), nullable=True),
        sa.Column("evaluator", sa.String(), nullable=False),
        sa.Column("evaluator_version", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_analysis_results_incident_id", "analysis_results", ["incident_id"])
    op.create_index("ix_analysis_results_case_id", "analysis_results", ["case_id"])
    op.create_index("ix_analysis_results_created_at", "analysis_results", ["created_at"])
    op.create_index("ix_analysis_results_status", "analysis_results", ["status"])


def downgrade() -> None:
    op.drop_table("analysis_results")
    op.drop_table("historical_rules")
    op.drop_table("historical_cases")
    op.drop_table("incidents")
