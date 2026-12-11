import re
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, field_validator

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=3000)]
Revision = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
EMAIL = re.compile(r"[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+")


class WorkspaceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Education(WorkspaceInput):
    institution: Label
    qualification: ShortText = ""
    field: ShortText = ""
    start: ShortText = ""
    end: ShortText = ""
    grade: ShortText = ""
    notes: Notes = ""


class Skill(WorkspaceInput):
    name: Label
    level: ShortText = ""
    evidence: Notes = ""


class Project(WorkspaceInput):
    name: Label
    description: Notes = ""
    technologies: ShortText = ""
    url: HttpUrl | None = None


class Experience(WorkspaceInput):
    organization: Label
    role: Label
    start: ShortText = ""
    end: ShortText = ""
    description: Notes = ""


class Certification(WorkspaceInput):
    name: Label
    issuer: ShortText = ""
    date: ShortText = ""
    url: HttpUrl | None = None


class Link(WorkspaceInput):
    label: Label
    url: HttpUrl


class CareerPreferences(WorkspaceInput):
    roles: ShortText = ""
    locations: ShortText = ""
    work_arrangement: ShortText = ""
    availability: ShortText = ""
    employment_type: ShortText = ""
    relocation: ShortText = ""
    salary_expectations: ShortText = ""
    notes: Notes = ""


class Achievement(WorkspaceInput):
    name: Label
    description: Notes = ""


class Profile(WorkspaceInput):
    name: ShortText = ""
    email: ShortText = ""
    phone: ShortText = ""
    location: ShortText = ""
    summary: Notes = ""
    education: list[Education] = Field(default_factory=list, max_length=50)
    skills: list[Skill] = Field(default_factory=list, max_length=100)
    projects: list[Project] = Field(default_factory=list, max_length=50)
    experience: list[Experience] = Field(default_factory=list, max_length=50)
    certifications: list[Certification] = Field(default_factory=list, max_length=50)
    achievements: list[Achievement] = Field(default_factory=list, max_length=50)
    links: list[Link] = Field(default_factory=list, max_length=50)
    preferences: CareerPreferences = Field(default_factory=CareerPreferences)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        if value and not EMAIL.fullmatch(value):
            raise ValueError("Enter a valid email address.")
        return value


class ProfileVersion(WorkspaceInput):
    revision: Revision | None


class ProfileSave(ProfileVersion):
    profile: Profile


class ResumeUpdate(WorkspaceInput):
    title: Label
    tags: list[Tag] = Field(max_length=12)


class Approval(ProfileVersion):
    selected: list[Annotated[int, Field(strict=True, ge=0, le=49)]] = Field(min_length=1, max_length=50)
