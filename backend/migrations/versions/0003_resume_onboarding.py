"""Persist candidate onboarding independently of confirmed profiles."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "candidate_onboarding",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("stage", sa.Integer(), nullable=False),
        sa.Column("resume_id", sa.String(32), sa.ForeignKey("resume_documents.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("draft", sa.JSON(), nullable=False),
        sa.Column("facts", sa.JSON(), nullable=False),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("revision", sa.String(32), nullable=False),
        sa.CheckConstraint("id = 1", name="single_onboarding"),
    )


def downgrade() -> None:
    op.drop_table("candidate_onboarding")
