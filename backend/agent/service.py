import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select, update

from backend.agent.client import MESSAGES, AgentError
from backend.agent.context import build_context, extraction_prompt, prompt_for
from backend.agent.models import (
    Context,
    Conversation,
    Guidance,
    Preferences,
    Reply,
    ResumeExtraction,
    Task,
)
from backend.database import SystemSetting
from backend.discovery.schemas import Plan
from backend.onboarding_extract import ExtractorQuotaExceeded, ExtractorUnavailable, validated

ACTIVE = {"pending", "running"}
logger = logging.getLogger(__name__)


def now():
    return datetime.now(UTC).isoformat()


def preferences(session):
    setting = session.get(SystemSetting, "assistant.settings")
    return Preferences.model_validate_json(setting.value_json) if setting else Preferences()


def task_view(row, *, messages=False):
    result = {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "category": row.kind,
        "status": row.state,
        "model": row.model,
        "error_code": row.error,
        "error": MESSAGES.get(row.error),
        "created_at": row.created_at,
        "started_at": row.started_at,
        "finished_at": row.finished_at,
        "context": [key for key, value in row.context.items() if value],
        "actions": row.actions,
        "retry_of": row.retry_of,
    }
    if row.started_at and row.finished_at:
        result["duration_seconds"] = round(
            (
                datetime.fromisoformat(row.finished_at) - datetime.fromisoformat(row.started_at)
            ).total_seconds(),
            2,
        )
    if messages:
        result.update(message=row.prompt, answer=row.answer, partial=row.partial)
    return result


class Assistant:
    def __init__(self, database, client):
        self.database = database
        self.client = client
        self.gate = threading.Lock()
        self.running = {}
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="careerreach-agy")

    def recover(self):
        with self.database.transaction(write=True) as session:
            session.execute(
                update(Task)
                .where(Task.state.in_(ACTIVE))
                .values(
                    state="interrupted",
                    finished_at=now(),
                    error="interrupted",
                    partial="",
                )
            )

    def close(self):
        with self.gate:
            for cancel in self.running.values():
                cancel.set()
        self.executor.shutdown(wait=True, cancel_futures=False)

    def stop(self, ident):
        with self.gate:
            if event := self.running.get(ident):
                event.set()

    def save_settings(self, payload):
        with self.gate:
            with self.database.transaction(write=True) as session:
                session.merge(
                    SystemSetting(key="assistant.settings", value_json=payload.model_dump_json())
                )
            if not payload.consent:
                for event in self.running.values():
                    event.set()

    def submit(self, conversation, kind, message, context, model=None, retry_of=None):
        with self.gate:
            with self.database.transaction(write=True) as session:
                config = preferences(session)
                if kind != "connection" and not config.consent:
                    raise AgentError("consent")
                if (
                    session.scalar(
                        select(func.count()).select_from(Task).where(Task.state.in_(ACTIVE))
                    )
                    >= config.concurrency
                ):
                    raise AgentError("busy")
                chat = session.get(Conversation, conversation) if conversation else None
                if conversation and chat is None:
                    raise LookupError()
                row = Task(
                    id=uuid4().hex,
                    conversation_id=conversation,
                    retry_of=retry_of,
                    kind=kind,
                    state="pending",
                    model=model or config.model,
                    prompt=message,
                    answer="",
                    partial="",
                    context=context.model_dump(),
                    actions=[],
                    created_at=now(),
                )
                session.add(row)
                if chat:
                    chat.updated_at = now()
                snapshot = task_view(row)
            cancel = threading.Event()
            ident = snapshot["id"]
            self.running[ident] = cancel
            self.executor.submit(self.execute, ident, cancel)
        return snapshot

    def execute(self, ident, cancel):
        answer = ""
        problem = None
        try:
            with self.database.transaction(write=True) as session:
                row = session.get(Task, ident)
                config = preferences(session)
                if row.kind != "connection" and not config.consent:
                    raise AgentError("consent")
                row.state, row.started_at = "running", now()
                kind, model, message = row.kind, row.model, row.prompt
                recent = []
                if row.conversation_id and row.context.get("history"):
                    recent = list(
                        session.scalars(
                            select(Task)
                            .where(
                                Task.conversation_id == row.conversation_id,
                                Task.state == "completed",
                            )
                            .order_by(Task.created_at.desc())
                            .limit(4)
                        )
                    )[::-1]
                context, row.actions = build_context(
                    session, Context.model_validate(row.context), recent
                )
            partial = ""
            last_write = 0.0

            def delta(value):
                nonlocal partial, last_write
                if kind in {"connection", "research_plan"} or len(partial) >= 16000:
                    return
                partial = (partial + value)[:16000]
                if time.monotonic() - last_write >= 0.1:
                    with self.database.transaction(write=True) as session:
                        session.get(Task, ident).partial = partial
                    last_write = time.monotonic()

            if cancel.is_set():
                raise AgentError("cancelled")
            status = self.client.status()
            if status["models"] and model not in status["models"]:
                raise AgentError("unsupported_model")
            if status["state"] in {"authentication", "incompatible", "unavailable"}:
                raise AgentError(status["state"])
            if kind == "connection":
                self.client.test(model, config.timeout, cancel, delta)
                answer = "Guarded inference test passed."
            elif kind == "research_plan":
                result = self.client.run(
                    "Convert the user text into filters for explicitly registered public research sources. "
                    "Do not browse, invent facts, select sites, or execute any action. "
                    "Only output the filter suggestions. User text: " + message,
                    Plan, model, config.timeout, cancel, delta,
                )
                answer = Plan.model_validate(result).model_dump_json()
            else:
                schema = Guidance if kind in {"profile", "roles"} else Reply
                result = self.client.run(
                    prompt_for(kind, message, context), schema, model, config.timeout, cancel, delta
                )
                answer = result.answer
                if isinstance(result, Guidance) and result.focus:
                    answer += "\n\n" + "\n".join("- " + item for item in result.focus)
        except AgentError as exc:
            problem = exc.code
        except Exception:
            logger.warning("Assistant task failed internally")
            problem = "crash"
        finally:
            with self.gate:
                if cancel.is_set():
                    answer, problem = "", "cancelled"
                try:
                    self.finish(ident, answer, problem)
                finally:
                    self.running.pop(ident, None)

    def finish(self, ident, answer, problem):
        with self.database.transaction(write=True) as session:
            row = session.get(Task, ident)
            if row:
                row.state = (
                    "cancelled" if problem == "cancelled" else "failed" if problem else "completed"
                )
                row.answer, row.error, row.partial, row.finished_at = answer, problem, "", now()

    def extract_resume(self, text):
        if not text.strip():
            return []
        with self.gate:
            with self.database.transaction(write=True) as session:
                config = preferences(session)
                if (
                    session.scalar(
                        select(func.count()).select_from(Task).where(Task.state.in_(ACTIVE))
                    )
                    >= config.concurrency
                ):
                    raise ExtractorUnavailable()
                ident = uuid4().hex
                session.add(
                    Task(
                        id=ident,
                        kind="extraction",
                        state="running",
                        model=config.model,
                        prompt="",
                        answer="",
                        partial="",
                        context={"resume_text": True},
                        actions=[],
                        created_at=now(),
                        started_at=now(),
                    )
                )
            cancel = threading.Event()
            self.running[ident] = cancel
        problem = None
        source = text[:12000]
        try:
            output = self.client.run(
                extraction_prompt(source),
                ResumeExtraction,
                config.model,
                config.timeout,
                cancel,
                lambda _: None,
            )
            if cancel.is_set():
                raise AgentError("cancelled")
            return validated([fact.model_dump() for fact in output.facts], source)
        except AgentError as exc:
            problem = exc.code
            if exc.code == "quota":
                raise ExtractorQuotaExceeded() from None
            if exc.code == "invalid_output":
                raise ValueError("Invalid structured extraction") from None
            raise ExtractorUnavailable() from None
        except (TypeError, ValueError, KeyError, AttributeError):
            problem = "invalid_output"
            raise
        finally:
            with self.gate:
                try:
                    self.finish(ident, "", problem)
                finally:
                    self.running.pop(ident, None)


class ResumeProvider:
    def __init__(self, assistant):
        self.assistant = assistant

    def extract(self, text):
        return self.assistant.extract_resume(text)
