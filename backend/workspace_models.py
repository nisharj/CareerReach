from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKey, Index, LargeBinary, String, text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


class CandidateProfile(Base):
    __tablename__ = "candidate_profile"
    __table_args__ = (CheckConstraint("id = 1", name="single_candidate"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    details: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[str]


class Resume(Base):
    __tablename__ = "resume_documents"
    __table_args__ = (
        Index("one_default_resume", "is_default", unique=True, sqlite_where=text("is_default = 1")),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    filename: Mapped[str]
    title: Mapped[str]
    mime: Mapped[str]
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    contents: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    extracted_text: Mapped[str] = mapped_column(deferred=True)
    tags: Mapped[list[str]] = mapped_column(JSON)
    is_default: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[str]


class Onboarding(Base):
    __tablename__ = "candidate_onboarding"
    __table_args__ = (CheckConstraint("id = 1", name="single_onboarding"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    stage: Mapped[int]
    resume_id: Mapped[str | None] = mapped_column(ForeignKey("resume_documents.id", ondelete="SET NULL"))
    status: Mapped[str]
    draft: Mapped[dict] = mapped_column(JSON)
    facts: Mapped[list] = mapped_column(JSON)
    fields: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[str] = mapped_column(String(32))
