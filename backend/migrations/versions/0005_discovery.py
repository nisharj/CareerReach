"""Persist discovery records, sources, evidence and research tasks."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE discovery_records (
            id VARCHAR PRIMARY KEY NOT NULL, kind VARCHAR NOT NULL,
            company_id VARCHAR REFERENCES discovery_records(id), facts JSON NOT NULL, overrides JSON NOT NULL,
            saved BOOLEAN NOT NULL, irrelevant BOOLEAN NOT NULL, notes VARCHAR NOT NULL,
            tags JSON NOT NULL, verification VARCHAR NOT NULL,
            discovered_at VARCHAR NOT NULL, checked_at VARCHAR
        )
    """)
    op.execute("CREATE INDEX ix_discovery_records_kind ON discovery_records(kind)")
    op.execute("CREATE INDEX ix_discovery_records_company_id ON discovery_records(company_id)")
    op.execute("""
        CREATE TABLE discovery_keys (
            key VARCHAR PRIMARY KEY NOT NULL,
            record_id VARCHAR NOT NULL REFERENCES discovery_records(id) ON DELETE CASCADE
        )
    """)
    op.execute("CREATE INDEX ix_discovery_keys_record_id ON discovery_keys(record_id)")
    op.execute("""
        CREATE TABLE research_sources (
            id VARCHAR PRIMARY KEY NOT NULL, company_id VARCHAR NOT NULL REFERENCES discovery_records(id),
            title VARCHAR NOT NULL, kind VARCHAR NOT NULL, url VARCHAR NOT NULL, last_fetched_at VARCHAR,
            cached JSON, fingerprint VARCHAR, resolved_url VARCHAR, UNIQUE (company_id, url)
        )
    """)
    op.execute("CREATE INDEX ix_research_sources_company_id ON research_sources(company_id)")
    op.execute("""
        CREATE TABLE research_evidence (
            id VARCHAR PRIMARY KEY NOT NULL,
            record_id VARCHAR NOT NULL REFERENCES discovery_records(id) ON DELETE CASCADE,
            source_id VARCHAR NOT NULL REFERENCES research_sources(id),
            field VARCHAR NOT NULL, value VARCHAR NOT NULL, excerpt VARCHAR NOT NULL,
            url VARCHAR NOT NULL, fingerprint VARCHAR NOT NULL, method VARCHAR NOT NULL,
            verification VARCHAR NOT NULL,
            retrieved_at VARCHAR NOT NULL, published VARCHAR,
            UNIQUE (record_id, source_id, field, fingerprint)
        )
    """)
    op.execute("CREATE INDEX ix_research_evidence_record_id ON research_evidence(record_id)")
    op.execute("""
        CREATE TABLE discovery_tasks (
            id VARCHAR PRIMARY KEY NOT NULL, status VARCHAR NOT NULL, parameters JSON NOT NULL,
            processed INTEGER NOT NULL, results JSON NOT NULL, errors JSON NOT NULL,
            created_at VARCHAR NOT NULL, started_at VARCHAR, finished_at VARCHAR
        )
    """)
    op.execute("CREATE INDEX ix_discovery_tasks_status ON discovery_tasks(status)")


def downgrade():
    for name in (
        "discovery_tasks",
        "research_evidence",
        "research_sources",
        "discovery_keys",
        "discovery_records",
    ):
        op.drop_table(name)
