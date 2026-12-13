import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import select

from backend.discovery.models import Evidence, Record, RecordKey, Source
from backend.discovery.schemas import Company, canonical_url, domain


def now() -> str:
    return datetime.now(UTC).isoformat()


def digest(text: str) -> str:
    return sha256(text.encode()).hexdigest()


def effective(row: Record) -> dict:
    values = {**row.facts, **row.overrides}
    return (
        Company.model_validate(values).model_dump(mode="json")
        if row.kind == "companies"
        else values
    )


def view(row: Record) -> dict:
    verification = row.verification
    facts = effective(row)
    if row.checked_at and verification in {"officially_published", "public_professional_source"}:
        age = datetime.now(UTC) - datetime.fromisoformat(row.checked_at)
        if age > timedelta(days=30 if row.kind == "contacts" else 2):
            verification = "outdated"
            if row.kind == "jobs":
                facts["vacancy"] = "outdated"
    confidence, reason = {
        "officially_published": ("high", "Published on the registered company site or job board."),
        "public_professional_source": (
            "medium",
            "Published by a public source selected for research.",
        ),
        "user_provided": ("unverified", "Provided by the user. No published source was checked."),
        "conflicting": ("low", "Sources disagree. Inspect the evidence before relying on it."),
        "outdated": ("low", "The last source check is too old to establish current status."),
        "unverified": ("unverified", "Source authority or the claim could not be verified."),
    }[verification]
    if row.kind == "jobs" and facts["vacancy"] == "unverified" and confidence == "high":
        confidence, reason = (
            "medium",
            "The page contains a posting, but its open status was not verified.",
        )
    if row.kind == "opportunities" and facts["category"] == "potential_opportunity":
        confidence, reason = ("low", facts["explanation"])
    return {
        "id": row.id,
        "kind": row.kind,
        "company_id": row.company_id,
        **facts,
        "verification": verification,
        "confidence": confidence,
        "verification_reason": reason,
        "saved": row.saved,
        "irrelevant": row.irrelevant,
        "notes": row.notes,
        "tags": row.tags,
        "discovered_at": row.discovered_at,
        "checked_at": row.checked_at,
        "user_fields": sorted(row.overrides),
    }


def source_view(row: Source) -> dict:
    return {
        "id": row.id,
        "company_id": row.company_id,
        "title": row.title,
        "kind": row.kind,
        "url": row.url,
        "last_fetched_at": row.last_fetched_at,
    }


def evidence_view(row: Evidence, source: Source) -> dict:
    return {
        "id": row.id,
        "record_id": row.record_id,
        "source_id": source.id,
        "source_type": source.kind,
        "source_title": source.title,
        "source_url": row.url,
        "field": row.field,
        "value": row.value,
        "excerpt": row.excerpt,
        "fingerprint": row.fingerprint,
        "extraction_method": row.method,
        "verification": row.verification,
        "retrieved_at": row.retrieved_at,
        "published": row.published,
    }


def record_keys(kind, facts, company_id, source=None, external_key=""):
    keys = []
    if kind == "companies":
        keys.append("domain:" + domain(facts["website"]))
    if kind == "jobs":
        keys.append("job:" + canonical_url(facts["application_url"]))
        if source and external_key:
            keys.append(f"board:{source.url}:{external_key}")
    if kind == "contacts":
        if facts.get("email"):
            keys.append("email:" + facts["email"].casefold())
        if facts.get("profile_url"):
            keys.append("profile:" + canonical_url(facts["profile_url"]))
        if not keys and facts.get("channel") and facts["name"] == "Recruitment inbox":
            keys.append("channel:" + canonical_url(facts["channel"]))
    if kind == "opportunities":
        signal_key = canonical_url(external_key) if external_key else facts["title"].casefold()
        keys.append(f"signal:{company_id}:{facts['category']}:{signal_key}")
    scope = "" if kind == "companies" else f"{company_id}:"
    return [digest(scope + key) for key in keys]


def find_records(session, keys):
    if not keys:
        return []
    result = session.scalars(select(RecordKey.record_id).where(RecordKey.key.in_(keys)).distinct())
    return [session.get(Record, ident) for ident in result]


def attach_keys(session, row, keys):
    for key in keys:
        if not session.get(RecordKey, key):
            session.add(RecordKey(key=key, record_id=row.id))


def new_record(kind, company_id, facts, **kwargs):
    return Record(
        id=uuid4().hex,
        kind=kind,
        company_id=company_id,
        facts=facts,
        overrides=kwargs.get("overrides", {}),
        saved=kwargs.get("saved", False),
        irrelevant=False,
        notes=kwargs.get("notes", ""),
        tags=kwargs.get("tags", []),
        verification=kwargs.get("verification", "user_provided"),
        discovered_at=now(),
    )


def create_manual(session, kind, company_id, facts, **kwargs):
    keys = record_keys(kind, facts, company_id)
    if find_records(session, keys):
        return None
    row = new_record(kind, company_id, {}, overrides=facts, **kwargs)
    session.add(row)
    session.flush()
    attach_keys(session, row, keys)
    return row


def update_manual(session, row, payload):
    changes = payload.model_dump(mode="json", exclude_unset=True, exclude_none=True)
    model_key = {"companies": "company", "contacts": "contact"}.get(row.kind)
    fields = changes.pop(model_key, {}) if model_key else {}
    if "company" in changes or "contact" in changes:
        return False
    if fields:
        keys = record_keys(row.kind, fields, row.company_id)
        if any(other.id != row.id for other in find_records(session, keys)):
            return False
        row.overrides = {**row.overrides, **fields}
        attach_keys(session, row, keys)
    for key, value in changes.items():
        setattr(row, key, value)
    return True


def persist(session, source, item, page_url, fingerprint, fetched_at, method):
    kind, facts = item["kind"], item["facts"]
    if kind == "companies":
        row = session.get(Record, source.company_id)
    else:
        keys = record_keys(kind, facts, source.company_id, source, item["key"])
        matches = find_records(session, keys)
        # A single source must never silently join two previously distinct records.
        if len(matches) > 1:
            for match in matches:
                match.verification = "conflicting"
            return None
        if matches:
            row = matches[0]
        else:
            row = new_record(kind, source.company_id, facts, verification=item["verification"])
            session.add(row)
            session.flush()
        attach_keys(session, row, keys)
    current = effective(row)
    provided = {key: value for key, value in facts.items() if value not in ("", None, [], False)}
    conflicts = any(
        current.get(key) not in ("", None, [], False, value)
        for key, value in provided.items()
        if key not in {"vacancy", "published"}
    )
    if conflicts or row.verification == "conflicting":
        row.verification = "conflicting"
    else:
        row.verification = item["verification"]
    row.facts = {
        **row.facts,
        **provided,
        **{key: value for key, value in row.facts.items() if value not in ("", None, [], False)},
    }
    if kind == "jobs" and facts.get("vacancy"):
        row.facts = {**row.facts, "vacancy": facts["vacancy"]}
    row.checked_at = fetched_at
    fields = set(provided)
    for field in sorted(fields):
        value = json.dumps(provided[field], ensure_ascii=False)
        old = session.scalar(
            select(Evidence).where(
                Evidence.record_id == row.id,
                Evidence.source_id == source.id,
                Evidence.field == field,
                Evidence.fingerprint == fingerprint,
            )
        )
        if old:
            continue
        session.add(
            Evidence(
                id=uuid4().hex,
                record_id=row.id,
                source_id=source.id,
                field=field,
                value=value,
                excerpt=item["excerpt"] or value[:800],
                url=page_url,
                fingerprint=fingerprint,
                method=method,
                verification=item["verification"],
                retrieved_at=fetched_at,
                published=facts.get("published"),
            )
        )
    return row
