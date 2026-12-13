from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base
from backend.workspace_schemas import Revision

ModelName = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}$")]
Category = Literal["careers", "profile", "resume", "writing", "roles", "extraction", "connection"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]


class Input(BaseModel, extra="forbid"):
    pass


class Context(Input):
    profile: bool = False
    projects: bool = False
    history: bool = False
    resume_id: Revision | None = None


class Preferences(Input):
    consent: bool = False
    model: ModelName = "gemini-4-hydrogen-low"
    timeout: int = Field(default=45, ge=10, le=120)
    defaults: Context = Field(default_factory=Context)
    concurrency: int = Field(default=1, ge=1, le=2)


class Message(Input):
    message: Text
    category: Literal["careers", "profile", "resume", "writing", "roles"] = "careers"
    context: Context = Field(default_factory=Context)
    model: ModelName | None = None


class Title(Input):
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
    ] = "New conversation"


class ToolRequest(Input):
    name: Literal[
        "get_candidate_profile",
        "get_candidate_skills",
        "get_candidate_education",
        "get_candidate_projects",
        "get_candidate_experience",
        "get_career_preferences",
        "list_resumes",
        "get_resume_metadata",
        "get_selected_resume_text",
    ]


class Reply(Input):
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16000)]


class Guidance(Reply):
    focus: list[Annotated[str, StringConstraints(max_length=500)]] = Field(
        default_factory=list, max_length=8
    )


class Fact(Input):
    field: Annotated[str, StringConstraints(max_length=70)]
    value: str | dict[str, str]
    evidence: Annotated[str, StringConstraints(min_length=1, max_length=3000)]


class ResumeExtraction(Input):
    facts: list[Fact] = Field(max_length=50)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(primary_key=True)
    title: Mapped[str]
    created_at: Mapped[str]
    updated_at: Mapped[str]


class Task(Base):
    __tablename__ = "agent_tasks"

    id: Mapped[str] = mapped_column(primary_key=True)
    conversation_id: Mapped[str | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    retry_of: Mapped[str | None]
    kind: Mapped[str]
    state: Mapped[str] = mapped_column(index=True)
    model: Mapped[str]
    prompt: Mapped[str]
    answer: Mapped[str]
    partial: Mapped[str]
    context: Mapped[dict] = mapped_column(JSON)
    actions: Mapped[list] = mapped_column(JSON)
    error: Mapped[str | None]
    created_at: Mapped[str]
    started_at: Mapped[str | None]
    finished_at: Mapped[str | None]
