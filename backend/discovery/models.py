from sqlalchemy import JSON, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


class Record(Base):
    __tablename__ = "discovery_records"

    id: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(index=True)
    company_id: Mapped[str | None] = mapped_column(ForeignKey("discovery_records.id"), index=True)
    facts: Mapped[dict] = mapped_column(JSON)
    overrides: Mapped[dict] = mapped_column(JSON)
    saved: Mapped[bool]
    irrelevant: Mapped[bool]
    notes: Mapped[str]
    tags: Mapped[list] = mapped_column(JSON)
    verification: Mapped[str]
    discovered_at: Mapped[str]
    checked_at: Mapped[str | None]


class RecordKey(Base):
    __tablename__ = "discovery_keys"

    key: Mapped[str] = mapped_column(primary_key=True)
    record_id: Mapped[str] = mapped_column(
        ForeignKey("discovery_records.id", ondelete="CASCADE"), index=True
    )


class Source(Base):
    __tablename__ = "research_sources"
    __table_args__ = (UniqueConstraint("company_id", "url"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("discovery_records.id"), index=True)
    title: Mapped[str]
    kind: Mapped[str]
    url: Mapped[str]
    last_fetched_at: Mapped[str | None]
    cached: Mapped[list | None] = mapped_column(JSON)
    fingerprint: Mapped[str | None]
    resolved_url: Mapped[str | None]


class Evidence(Base):
    __tablename__ = "research_evidence"
    __table_args__ = (UniqueConstraint("record_id", "source_id", "field", "fingerprint"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    record_id: Mapped[str] = mapped_column(
        ForeignKey("discovery_records.id", ondelete="CASCADE"), index=True
    )
    source_id: Mapped[str] = mapped_column(ForeignKey("research_sources.id"))
    field: Mapped[str]
    value: Mapped[str]
    excerpt: Mapped[str]
    url: Mapped[str]
    fingerprint: Mapped[str]
    method: Mapped[str]
    verification: Mapped[str]
    retrieved_at: Mapped[str]
    published: Mapped[str | None]


class ResearchTask(Base):
    __tablename__ = "discovery_tasks"

    id: Mapped[str] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(index=True)
    parameters: Mapped[dict] = mapped_column(JSON)
    processed: Mapped[int]
    results: Mapped[list] = mapped_column(JSON)
    errors: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[str]
    started_at: Mapped[str | None]
    finished_at: Mapped[str | None]
