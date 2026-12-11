from datetime import UTC, datetime
from hashlib import sha256
from pathlib import PureWindowsPath
from urllib.parse import quote, unquote
from uuid import uuid4

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session, undefer

from backend.database import Database
from backend.local_http import data, error
from backend.resume_extract import MAX_FILE, MIME, DocumentError, DocumentTooLarge, document_filename
from backend.resume_worker import extract_document
from backend.workspace_models import CandidateProfile, Resume
from backend.workspace_schemas import (
    EMAIL,
    Approval,
    Link,
    Profile,
    ProfileSave,
    ProfileVersion,
    ResumeUpdate,
)


def timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def get_profile(session: Session) -> CandidateProfile | None:
    return session.get(CandidateProfile, 1)


def snapshot(row: CandidateProfile | None) -> dict:
    if row is None:
        return {"profile": None, "revision": None, "updated_at": None}
    return {"profile": row.details, "revision": row.revision, "updated_at": row.updated_at}


def save_profile(session: Session, row: CandidateProfile | None, profile: Profile) -> dict:
    if row is None:
        row = CandidateProfile(id=1)
        session.add(row)
    row.details = profile.model_dump(mode="json")
    row.revision = uuid4().hex
    row.updated_at = timestamp()
    return snapshot(row)


def metadata(row: Resume) -> dict:
    return {
        "id": row.id, "filename": row.filename, "title": row.title, "mime": row.mime,
        "size": row.size, "sha256": row.sha256, "tags": row.tags, "is_default": row.is_default,
        "created_at": row.created_at,
    }


def suggestions(text: str) -> list[dict]:
    result = []
    for raw in text.splitlines():
        line = raw.strip()
        label, _, value = line.partition(":")
        value = value.strip()
        field = label.casefold()
        if field == "email":
            email_seen = any(item["field"] == "email" for item in result)
            if len(value) <= 250 and EMAIL.fullmatch(value) and not email_seen:
                result.append({"field": "email", "value": value, "evidence": line})
        elif field == "skills" and len(line) <= 1500:
            for skill in value.split(","):
                skill = skill.strip()
                item = {"field": "skills", "value": skill, "evidence": line}
                if 0 < len(skill) <= 160 and item not in result:
                    result.append(item)
        elif field in {"portfolio", "website", "linkedin", "github"} and len(line) <= 250:
            try:
                link = Link(label=label.strip(), url=value.strip()).model_dump(mode="json")
            except ValidationError:
                continue
            result.append({"field": "links", "value": link, "evidence": line})
        if len(result) >= 50:
            break
    return [{"id": index, **item} for index, item in enumerate(result[:50])]


def review(profile: Profile, selected: list[dict]) -> Profile:
    details = profile.model_dump(mode="json")
    for item in selected:
        field, value = item["field"], item["value"]
        if field == "email":
            details["email"] = value
        elif field == "skills" and not any(
            skill["name"].casefold() == value.casefold() for skill in details["skills"]
        ):
            details["skills"].append({"name": value})
        elif field == "links" and not any(link["url"] == value["url"] for link in details["links"]):
            details["links"].append(value)
    return Profile.model_validate(details)


def changed(request: Request):
    return error(request, 409, "profile_changed", "The profile changed. Reload it before saving again.")


def missing_resume(request: Request):
    return error(request, 404, "resume_not_found", "This resume could not be found.")


async def upload_bytes(request: Request) -> bytes:
    length = request.headers.get("content-length")
    if length and (
        not length.isascii() or not length.isdecimal() or len(length) > 10 or int(length) > MAX_FILE
    ):
        raise DocumentTooLarge("Resumes can be up to 8 MiB.")
    contents = bytearray()
    async for chunk in request.stream():
        if len(chunk) + len(contents) > MAX_FILE:
            raise DocumentTooLarge("Resumes can be up to 8 MiB.")
        contents.extend(chunk)
    return bytes(contents)


def workspace_router(database: Database) -> APIRouter:
    router = APIRouter()

    @router.get("/profile")
    def read_profile(request: Request):
        with database.transaction() as session:
            return data(request, snapshot(get_profile(session)))

    @router.put("/profile")
    def write_profile(request: Request, payload: ProfileSave):
        with database.transaction(write=True) as session:
            row = get_profile(session)
            if payload.revision != (row.revision if row else None):
                return changed(request)
            return data(request, save_profile(session, row, payload.profile))

    @router.delete("/profile")
    def delete_profile(request: Request, payload: ProfileVersion):
        with database.transaction(write=True) as session:
            row = get_profile(session)
            if payload.revision != (row.revision if row else None):
                return changed(request)
            if row:
                session.delete(row)
            return data(request, snapshot(None))

    @router.get("/resumes")
    def list_resumes(request: Request):
        with database.transaction() as session:
            rows = session.scalars(select(Resume).order_by(Resume.created_at.desc(), Resume.id))
            return data(request, {"resumes": [metadata(row) for row in rows]})

    @router.post("/resumes")
    async def upload_resume(request: Request):
        if request.headers.get("content-type") != "application/octet-stream":
            return error(request, 415, "invalid_content_type", "Send one PDF or DOCX as binary data.")
        try:
            name = unquote(request.headers.get("x-careerreach-filename", ""), errors="strict")
            name, extension = document_filename(name)
            contents = await upload_bytes(request)
            extracted = await run_in_threadpool(extract_document, contents, extension)
        except DocumentTooLarge as exc:
            return error(request, 413, "resume_too_large", str(exc))
        except DocumentError as exc:
            return error(request, 422, "invalid_resume", str(exc))
        except UnicodeDecodeError:
            return error(request, 422, "invalid_resume", "Choose a PDF or DOCX with a valid filename.")
        if await request.is_disconnected():
            return error(request, 499, "upload_cancelled", "The upload was cancelled.")

        digest = sha256(contents).hexdigest()
        with database.transaction(write=True) as session:
            if session.scalar(select(Resume.id).where(Resume.sha256 == digest)):
                return error(request, 409, "duplicate_resume", "This document is already in your library.")
            row = Resume(
                id=uuid4().hex, filename=name, title=PureWindowsPath(name).stem, mime=MIME[extension],
                size=len(contents), sha256=digest, contents=contents, extracted_text=extracted,
                tags=[], is_default=False, created_at=timestamp(),
            )
            session.add(row)
            return data(request, metadata(row), 201)

    @router.get("/resumes/{resume_id}")
    def resume_detail(request: Request, resume_id: str):
        with database.transaction() as session:
            row = session.get(Resume, resume_id, options=(undefer(Resume.extracted_text),))
            if row is None:
                return missing_resume(request)
            return data(request, {
                **metadata(row), "text": row.extracted_text, "suggestions": suggestions(row.extracted_text),
            })

    @router.get("/resumes/{resume_id}/download")
    def download_resume(request: Request, resume_id: str):
        with database.transaction() as session:
            row = session.get(Resume, resume_id, options=(undefer(Resume.contents),))
            if row is None:
                return missing_resume(request)
            disposition = f"attachment; filename*=UTF-8''{quote(row.filename, safe='')}"
            return Response(
                row.contents, media_type="application/octet-stream",
                headers={"Content-Disposition": disposition},
            )

    @router.patch("/resumes/{resume_id}")
    def edit_resume(request: Request, resume_id: str, payload: ResumeUpdate):
        with database.transaction(write=True) as session:
            row = session.get(Resume, resume_id)
            if row is None:
                return missing_resume(request)
            row.title = payload.title
            row.tags = list({tag.casefold(): tag for tag in payload.tags}.values())
            return data(request, metadata(row))

    @router.put("/resumes/{resume_id}/default")
    def default_resume(request: Request, resume_id: str):
        with database.transaction(write=True) as session:
            row = session.get(Resume, resume_id)
            if row is None:
                return missing_resume(request)
            session.execute(update(Resume).where(Resume.is_default.is_(True), Resume.id != resume_id)
                            .values(is_default=False))
            row.is_default = True
            return data(request, metadata(row))

    @router.delete("/resumes/{resume_id}")
    def delete_resume(request: Request, resume_id: str):
        with database.transaction(write=True) as session:
            row = session.get(Resume, resume_id)
            if row is None:
                return missing_resume(request)
            session.delete(row)
            return data(request, {"deleted": True})

    @router.post("/resumes/{resume_id}/approve")
    def approve_resume(request: Request, resume_id: str, payload: Approval):
        with database.transaction(write=True) as session:
            document = session.get(Resume, resume_id)
            if document is None:
                return missing_resume(request)
            row = get_profile(session)
            if payload.revision != (row.revision if row else None):
                return changed(request)
            available = suggestions(document.extracted_text)
            if max(payload.selected) >= len(available):
                return error(request, 422, "invalid_suggestion", "Choose suggestions from this resume.")
            profile = Profile.model_validate(row.details) if row else Profile()
            try:
                approved = review(profile, [available[index] for index in dict.fromkeys(payload.selected)])
            except ValidationError:
                return error(request, 422, "profile_limit", "The updates exceed the profile field limits.")
            return data(request, save_profile(session, row, approved))

    return router
