"""Add the candidate profile and resume library."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "candidate_profile",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("revision", sa.String(32), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.CheckConstraint("id = 1", name="single_candidate"),
    )
    op.create_table(
        "resume_documents",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("mime", sa.String(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False, unique=True),
        sa.Column("contents", sa.LargeBinary(), nullable=False),
        sa.Column("extracted_text", sa.String(), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index(
        "one_default_resume", "resume_documents", ["is_default"], unique=True,
        sqlite_where=sa.text("is_default = 1"),
    )


def downgrade() -> None:
    op.drop_table("resume_documents")
    op.drop_table("candidate_profile")
