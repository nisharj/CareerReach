import asyncio
import json
from uuid import uuid4

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import or_, select
from starlette.concurrency import run_in_threadpool

from backend.agent.client import MESSAGES, AgentError
from backend.agent.models import Context, Conversation, Message, Preferences, Revision, Task, Title
from backend.agent.service import ACTIVE, now, preferences, task_view
from backend.local_http import data, error


def conversation_view(row):
    return {
        "id": row.id,
        "title": row.title,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def missing(request):
    return error(request, 404, "not_found", "The conversation or task could not be found.")


def router_for(assistant):
    router = APIRouter()
    database = assistant.database

    @router.get("/agy/status")
    def agy_status(request: Request, usage: bool = False):
        status = assistant.client.status(usage=usage)
        with database.transaction() as session:
            last = session.scalar(
                select(Task.finished_at)
                .where(Task.state == "completed")
                .order_by(Task.finished_at.desc())
                .limit(1)
            )
        return data(
            request,
            {**status, "last_success": last, "error_message": MESSAGES.get(status["error"])},
        )

    @router.get("/agy/settings")
    def get_settings(request: Request):
        with database.transaction() as session:
            return data(request, preferences(session).model_dump())

    @router.put("/agy/settings")
    def save_settings(request: Request, payload: Preferences):
        assistant.save_settings(payload)
        return data(request, payload.model_dump())

    @router.post("/agy/test")
    def test_connection(request: Request):
        return data(request, assistant.submit(None, "connection", "", Context()), 202)

    @router.get("/conversations")
    def conversations(request: Request, q: str = Query("", max_length=100)):
        with database.transaction() as session:
            query = select(Conversation).order_by(Conversation.updated_at.desc()).limit(100)
            if q:
                matching = select(Task.conversation_id).where(
                    or_(
                        Task.prompt.contains(q, autoescape=True),
                        Task.answer.contains(q, autoescape=True),
                    )
                )
                query = query.where(
                    or_(
                        Conversation.title.contains(q, autoescape=True),
                        Conversation.id.in_(matching),
                    )
                )
            return data(
                request,
                {"conversations": [conversation_view(row) for row in session.scalars(query)]},
            )

    @router.post("/conversations")
    def create_conversation(request: Request, payload: Title):
        with database.transaction(write=True) as session:
            row = Conversation(
                id=uuid4().hex, title=payload.title, created_at=now(), updated_at=now()
            )
            session.add(row)
            return data(request, conversation_view(row), 201)

    @router.patch("/conversations/{ident}")
    def rename(request: Request, ident: Revision, payload: Title):
        with database.transaction(write=True) as session:
            row = session.get(Conversation, ident)
            if row is None:
                return missing(request)
            row.title, row.updated_at = payload.title, now()
            return data(request, conversation_view(row))

    @router.delete("/conversations/{ident}")
    def delete(request: Request, ident: Revision):
        with database.transaction(write=True) as session:
            row = session.get(Conversation, ident)
            if row is None:
                return missing(request)
            if session.scalar(
                select(Task.id)
                .where(Task.conversation_id == ident, Task.state.in_(ACTIVE))
                .limit(1)
            ):
                raise AgentError("busy")
            session.delete(row)
        return data(request, {"deleted": True})

    @router.get("/conversations/{ident}")
    @router.get("/conversations/{ident}/messages")
    def conversation(
        request: Request, ident: Revision, before: str | None = Query(None, max_length=45)
    ):
        with database.transaction() as session:
            row = session.get(Conversation, ident)
            if row is None:
                return missing(request)
            query = (
                select(Task)
                .where(Task.conversation_id == ident)
                .order_by(Task.created_at.desc())
                .limit(50)
            )
            if before:
                query = query.where(Task.created_at < before)
            turns = list(session.scalars(query))[::-1]
            return data(
                request,
                {
                    **conversation_view(row),
                    "turns": [task_view(turn, messages=True) for turn in turns],
                    "older_before": turns[0].created_at if len(turns) == 50 else None,
                },
            )

    @router.post("/conversations/{ident}/messages")
    def send(request: Request, ident: Revision, payload: Message):
        try:
            row = assistant.submit(
                ident, payload.category, payload.message, payload.context, payload.model
            )
        except LookupError:
            return missing(request)
        return data(request, row, 202)

    @router.get("/agent/history")
    @router.get("/agent/tasks")
    def history(
        request: Request,
        status: str = Query("", max_length=30),
        category: str = Query("", max_length=30),
        date: str = Query("", pattern=r"^(?:\d{4}-\d{2}-\d{2})?$"),
        q: str = Query("", max_length=100),
    ):
        with database.transaction() as session:
            query = select(Task).order_by(Task.created_at.desc()).limit(100)
            if status:
                query = query.where(Task.state == status)
            if category:
                query = query.where(Task.kind == category)
            if date:
                query = query.where(Task.created_at.startswith(date))
            if q:
                query = query.where(
                    or_(
                        Task.id.contains(q, autoescape=True),
                        Task.model.contains(q, autoescape=True),
                        Task.conversation_id.in_(
                            select(Conversation.id).where(
                                Conversation.title.contains(q, autoescape=True)
                            )
                        ),
                    )
                )
            return data(request, {"tasks": [task_view(row) for row in session.scalars(query)]})

    def load_task(ident, messages=False):
        with database.transaction() as session:
            row = session.get(Task, ident)
            return task_view(row, messages=messages and bool(row.conversation_id)) if row else None

    @router.get("/agent/tasks/{ident}")
    def task(request: Request, ident: Revision):
        result = load_task(ident)
        return data(request, result) if result else missing(request)

    @router.get("/agent/tasks/{ident}/stream")
    async def stream(request: Request, ident: Revision):
        if not await run_in_threadpool(load_task, ident):
            return missing(request)

        async def events():
            previous = None
            idle = 0
            while not await request.is_disconnected():
                current = await run_in_threadpool(load_task, ident, True)
                if current is None:
                    return
                if current != previous:
                    event = {"pending": "task.created", "running": "task.started"}.get(
                        current["status"],
                        "task." + current["status"],
                    )
                    if previous and current["status"] == "running":
                        event = "response.delta"
                    # Snapshots replay the latest visible text when a browser reconnects.
                    yield f"event: {event}\ndata: {json.dumps(current)}\n\n"
                    previous, idle = current, 0
                if current["status"] not in ACTIVE:
                    return
                idle += 1
                if idle % 40 == 0:
                    yield ": keep-alive\n\n"
                await asyncio.sleep(0.2)

        return StreamingResponse(
            events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
        )

    @router.post("/agent/tasks/{ident}/cancel")
    def cancel(request: Request, ident: Revision):
        row = load_task(ident)
        if not row:
            return missing(request)
        assistant.stop(ident)
        return data(request, row, 202)

    @router.post("/agent/tasks/{ident}/retry")
    def retry(request: Request, ident: Revision):
        with database.transaction() as session:
            row = session.get(Task, ident)
            if not row:
                return missing(request)
            if row.state in ACTIVE or not row.conversation_id:
                return error(request, 409, "not_retryable", "This task cannot be retried here.")
            args = (
                row.conversation_id,
                row.kind,
                row.prompt,
                Context.model_validate(row.context),
                row.model,
                row.id,
            )
        return data(request, assistant.submit(*args), 202)

    return router
