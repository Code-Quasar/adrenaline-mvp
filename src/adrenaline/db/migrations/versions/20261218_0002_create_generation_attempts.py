"""create generation attempts

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-18 17:45:53.126665
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "generation_attempts",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("model_id", sa.String(length=100), nullable=False),
        sa.Column("compiler_version", sa.String(length=50), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("request", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("background", sa.Boolean(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "submitting",
                "running",
                "succeeded",
                "failed",
                "outcome_unknown",
                "cancelled",
                name="attemptstatus",
                native_enum=False,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("provider_job_id", sa.String(length=200), nullable=True),
        sa.Column("estimated_usd", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column(
            "estimate_price_versions", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("actual_usd", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column("actual_price_versions", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("usage", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("output_key", sa.String(length=512), nullable=True),
        sa.Column("output_sha256", sa.String(length=64), nullable=True),
        sa.Column("output_bytes", sa.Integer(), nullable=True),
        sa.Column("probe", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("validation_issues", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_kind", sa.String(length=50), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_generation_attempts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_generation_attempts")),
        sa.UniqueConstraint("provider_job_id", name=op.f("uq_generation_attempts_provider_job_id")),
    )
    op.create_index(
        op.f("ix_generation_attempts_fingerprint"),
        "generation_attempts",
        ["fingerprint"],
        unique=False,
    )
    op.create_index(
        op.f("ix_generation_attempts_workspace_id"),
        "generation_attempts",
        ["workspace_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_generation_attempts_workspace_id"), table_name="generation_attempts")
    op.drop_index(op.f("ix_generation_attempts_fingerprint"), table_name="generation_attempts")
    op.drop_table("generation_attempts")
