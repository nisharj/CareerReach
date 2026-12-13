import ipaddress
import re
from datetime import date
from typing import Annotated, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

from backend.discovery.fetch import PublicFetchError, _is_public, _target

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Excerpt = Annotated[str, StringConstraints(strip_whitespace=True, max_length=800)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
Category = Literal["jobs", "companies", "startups", "contacts", "opportunities"]
SourceType = Literal["greenhouse", "lever", "ashby", "company_page", "career_page", "public_feed"]
Verification = Literal[
    "officially_published",
    "public_professional_source",
    "user_provided",
    "unverified",
    "conflicting",
    "outdated",
]
Board = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$")]
_EMAIL = r"^[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
Email = Annotated[str, StringConstraints(strip_whitespace=True, max_length=254, pattern=_EMAIL)]
_SENSITIVE_QUERY = re.compile(
    r"token|secret|password|signature|authorization|credential|api[-_]?key|^email$|^session",
    re.I,
)


def has_sensitive_query(value: str) -> bool:
    return any(_SENSITIVE_QUERY.search(key) for key, _ in parse_qsl(urlsplit(value).query))


def public_link(value: str) -> str:
    try:
        target = _target(value)
    except PublicFetchError as exc:
        raise ValueError(str(exc)) from None
    if has_sensitive_query(target.url):
        raise ValueError("Use a public link without credentials or personal parameters.")
    try:
        address = ipaddress.ip_address(target.host)
    except ValueError:
        return target.url
    if not _is_public(address):
        raise ValueError("Use a public IP address.")
    return target.url


PublicLink = Annotated[str, StringConstraints(max_length=2048), AfterValidator(public_link)]


def canonical_url(value: str) -> str:
    parts = urlsplit(value)
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in {"gclid", "fbclid", "msclkid"}
    ]
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path.rstrip("/") or "/", urlencode(query), "")
    )


def domain(value: str) -> str:
    return urlsplit(value).netloc.removeprefix("www.").lower()


class Input(BaseModel, extra="forbid"):
    pass


class Company(Input):
    name: Name
    website: PublicLink
    industry: Short = ""
    description: Description = ""
    location: Short = ""
    founded: Short = ""
    size: Short = ""
    funding: Short = ""
    stage: Short = ""
    technologies: list[Name] = Field(default_factory=list, max_length=20)
    careers: PublicLink | None = None
    startup: bool = False


class Contact(Input):
    name: Name
    designation: Short = ""
    department: Short = ""
    email: Email | None = None
    profile_url: PublicLink | None = None
    channel: PublicLink | None = None


class ManualContact(Contact):
    company_id: Identifier
    saved: bool = True
    tags: list[Name] = Field(default_factory=list, max_length=15)
    notes: Description = ""


class Job(Input):
    title: Name
    location: Short = ""
    employment: Short = ""
    arrangement: Literal["remote", "hybrid", "on_site"] | None = None
    experience: Short = ""
    fresher: bool | None = None
    required_skills: list[Name] = Field(default_factory=list, max_length=20)
    preferred_skills: list[Name] = Field(default_factory=list, max_length=20)
    description: Description = ""
    application_url: PublicLink
    published: date | None = None
    salary: Short = ""
    vacancy: Literal["confirmed", "unverified", "outdated"] = "unverified"


class Opportunity(Input):
    title: Name
    category: Literal[
        "confirmed_vacancy", "explicit_hiring_signal", "potential_opportunity", "unverified_lead"
    ]
    location: Short = ""
    roles: list[Name] = Field(default_factory=list, max_length=20)
    published: date | None = None
    explanation: Excerpt
    next_action: Excerpt


class SourceInput(Input):
    company_id: Identifier
    kind: SourceType
    board: Board | None = None
    url: PublicLink | None = None
    title: Name

    @model_validator(mode="after")
    def valid_seed(self):
        if self.kind in {"greenhouse", "lever", "ashby"}:
            if not self.board or self.url:
                raise ValueError("Provide only a public board identifier.")
        elif not self.url or self.board or urlsplit(self.url).query:
            raise ValueError("Provide an explicitly selected public page without a query string.")
        return self


class Filters(Input):
    keywords: Short = ""
    title: Short = ""
    location: Short = ""
    skills: list[Name] = Field(default_factory=list, max_length=12)
    arrangement: Literal["remote", "hybrid", "on_site"] | None = None
    experience: Short = ""
    employment: Short = ""
    company: Short = ""
    industry: Short = ""
    stage: Short = ""
    size: Short = ""
    published_after: date | None = None
    fresher: bool | None = None
    hiring: bool | None = None


class Search(Filters):
    category: Category = "jobs"
    source_ids: list[Identifier] = Field(min_length=1, max_length=10)
    maximum: int = Field(default=50, ge=1, le=100)
    refresh: bool = False


class Plan(Filters):
    category: Category = "jobs"
    maximum: int = Field(default=50, ge=1, le=100)


class PlanInput(Input):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]


class RecordPatch(Input):
    saved: bool | None = None
    irrelevant: bool | None = None
    notes: Description | None = None
    tags: list[Name] | None = Field(default=None, max_length=15)
    company: Company | None = None
    contact: Contact | None = None
