from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Request
from sqlalchemy import update

from backend.database import Database
from backend.local_http import data, error
from backend.onboarding_extract import IDENTITIES, QUESTIONS, apply_facts, classify, extract
from backend.workspace_api import get_profile, missing_resume, save_profile
from backend.workspace_models import Onboarding, Resume
from backend.workspace_schemas import Profile, Revision, WorkspaceInput


class Start(WorkspaceInput):
    resume_id: Revision | None


class Progress(WorkspaceInput):
    revision: Revision
    stage: Literal[2, 3, 4]
    profile: Profile


class Confirm(WorkspaceInput):
    revision: Revision
    profile: Profile
    confirmed: Literal[True]


class Analyze(WorkspaceInput):
    revision: Revision
    online_consent: bool = False


def present(row, profile, default):
    completed = profile is not None
    draft = profile.details if completed else (row.draft if row else Profile().model_dump(mode="json"))
    facts = row.facts if row and not completed else []
    fields = classify(draft, facts, confirmed=completed)
    questions = [
        {"field": field, "label": label}
        for field, label in QUESTIONS.items() if fields[field] in {"missing", "ambiguous"}
    ]
    questions.extend(
        {"field": field, "label": f"Which {field} should be saved?"}
        for field in ("email", "phone", "location", "summary") if fields[field] == "ambiguous"
    )
    return {
        "completed": completed, "draft": draft, "facts": facts, "fields": fields, "questions": questions,
        "stage": row.stage if row else 1, "revision": row.revision if row else None,
        "extraction_status": row.status if row else "pending", "resume_id": row.resume_id if row else None,
        "default_resume": default,
        "completeness": round(100 * sum(bool(fields[field] not in {"missing", "ambiguous"})
                                        for field in QUESTIONS) / len(QUESTIONS)),
    }


def conflict(request):
    return error(request, 409, "onboarding_changed", "Onboarding changed. Reload before continuing.")


def onboarding_router(database: Database, provider=None) -> APIRouter:
    router = APIRouter(prefix="/onboarding")

    @router.get("")
    def status(request: Request):
        with database.transaction() as session:
            profile = get_profile(session)
            default = session.query(Resume.id, Resume.title).filter(Resume.is_default.is_(True)).first()
            return data(request, present(
                session.get(Onboarding, 1), profile,
                {"id": default.id, "title": default.title} if default else None,
            ))

    @router.post("/start")
    def start(request: Request, payload: Start):
        with database.transaction(write=True) as session:
            if get_profile(session) or session.get(Onboarding, 1):
                return conflict(request)
            document = session.get(Resume, payload.resume_id) if payload.resume_id else None
            if payload.resume_id and document is None:
                return missing_resume(request)
            row = Onboarding(
                id=1, stage=2, resume_id=payload.resume_id, status="pending" if document else "manual",
                draft=Profile().model_dump(mode="json"), facts=[], fields={}, revision=uuid4().hex,
            )
            session.add(row)
            return data(request, present(row, None, None))

    @router.post("/analyze")
    def analyze(request: Request, payload: Analyze):
        with database.transaction() as session:
            row = session.get(Onboarding, 1)
            if get_profile(session) or not row or row.revision != payload.revision or row.status != "pending":
                return conflict(request)
            document = session.get(Resume, row.resume_id) if row.resume_id else None
            resume_id = row.resume_id
            text = document.extracted_text if document else ""
        extracted = extract(text, provider=provider, consent=payload.online_consent) if text.strip() else None
        with database.transaction(write=True) as session:
            row = session.get(Onboarding, 1)
            if (get_profile(session) or not row or row.revision != payload.revision
                    or row.status != "pending" or row.resume_id != resume_id):
                return conflict(request)
            row.facts = extracted.facts if extracted else []
            # Hold back ambiguous single-valued facts until the user chooses a value.
            statuses = classify({}, row.facts)
            safe = [
                fact for fact in row.facts
                if fact["field"] in IDENTITIES or statuses.get(fact["field"]) != "ambiguous"
            ]
            row.draft = apply_facts(Profile(), safe).model_dump(mode="json")
            row.status = extracted.status if extracted else "no_text" if resume_id else "manual"
            row.fields = classify(row.draft, row.facts)
            row.revision = uuid4().hex
            return data(request, present(row, None, None))

    @router.put("")
    def progress(request: Request, payload: Progress):
        with database.transaction(write=True) as session:
            row = session.get(Onboarding, 1)
            if get_profile(session) or not row or row.revision != payload.revision or row.status == "pending":
                return conflict(request)
            row.stage = payload.stage
            row.draft = payload.profile.model_dump(mode="json")
            row.fields = classify(row.draft, row.facts)
            row.revision = uuid4().hex
            return data(request, present(row, None, None))

    @router.post("/confirm")
    def confirm(request: Request, payload: Confirm):
        with database.transaction(write=True) as session:
            row = session.get(Onboarding, 1)
            if get_profile(session) or not row or row.revision != payload.revision or row.stage != 4:
                return conflict(request)
            snapshot = save_profile(session, None, payload.profile)
            document = session.get(Resume, row.resume_id) if row.resume_id else None
            if document:
                session.execute(update(Resume).where(Resume.is_default.is_(True)).values(is_default=False))
                document.is_default = True
            row.status = "confirmed"
            row.draft = {}
            row.fields = classify(snapshot["profile"], row.facts, confirmed=True)
            return data(request, snapshot)

    return router
