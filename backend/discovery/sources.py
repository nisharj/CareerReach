import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

from defusedxml.ElementTree import fromstring
from pydantic import ValidationError

from backend.discovery.fetch import FetchedPage, PublicFetchError
from backend.discovery.schemas import Company, Contact, Job, Opportunity, domain

MAX_ITEMS = 100
ROLE = re.compile(
    r"\b(recruit\w*|talent acquisition|human resources|hr|hiring manager|"
    r"engineering manager|team lead|founder)\b",
    re.I,
)
INBOX = re.compile(
    r"^(careers?|recruit(?:ing|ment)?|jobs?|talent(?:acquisition)?|hr)(?:[._+-][a-z0-9-]+)?$", re.I
)
HIRING = re.compile(
    r"\b(?:we are hiring|we're hiring|now hiring|applications are open|join our team)\b", re.I
)
POTENTIAL = re.compile(
    r"\b(?:new office|opens? (?:a|its) office|new engineering team|expanding into)\b", re.I
)
UNVERIFIED = re.compile(r"\b(?:reportedly hiring|reported recruitment plans)\b", re.I)
NEGATION = re.compile(
    r"\b(?:not hiring|no vacancies|hiring freeze|used to|previously|no longer|closed)\b", re.I
)


@dataclass(frozen=True)
class Adapter:
    name: str
    strategy: str
    input: str
    interval: float
    method: str
    limitation: str

    def manifest(self, kind):
        return {
            "kind": kind,
            "name": self.name,
            "input": self.input,
            "fetching": self.strategy,
            "interval_seconds": self.interval,
            "parsing": self.method,
            "evidence": "Source URL, retrieved timestamp, content hash and field excerpt",
            "search": "Filter results locally from explicitly registered sources",
            "limitations": self.limitation,
        }


ADAPTERS = {
    "greenhouse": Adapter(
        "Greenhouse", "Documented public GET", "Board token", 2, "greenhouse_json", "One board"
    ),
    "lever": Adapter(
        "Lever", "Documented public GET", "Site identifier", 2, "lever_json", "One global-host site"
    ),
    "ashby": Adapter(
        "Ashby", "Documented public GET", "Job board name", 2, "ashby_json", "One public board"
    ),
    "company_page": Adapter(
        "Company website",
        "Single robots-checked page",
        "Public page URL",
        3,
        "public_html",
        "Server-rendered evidence only",
    ),
    "career_page": Adapter(
        "Careers or recruitment page",
        "Single robots-checked page",
        "Public page URL",
        3,
        "public_html",
        "JobPosting JSON-LD and explicitly published contacts",
    ),
    "public_feed": Adapter(
        "Public feed",
        "Single robots-checked page",
        "RSS or Atom URL",
        3,
        "public_feed",
        "Hiring signals only, no inferred vacancies",
    ),
}


def source_url(kind: str, board: str | None, url: str | None) -> str:
    if kind == "greenhouse":
        return f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"
    if kind == "lever":
        return f"https://api.lever.co/v0/postings/{board}?mode=json"
    if kind == "ashby":
        return f"https://api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true"
    return url


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.visible = []
        self.jsonld = []
        self.mail = []
        self.hidden = ""
        self.script = None
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"script", "style", "noscript", "template"}:
            self.hidden = tag
            if tag == "script" and attrs.get("type") == "application/ld+json":
                self.script = []
        elif tag == "a" and not self.hidden:
            url = attrs.get("href") or ""
            if url.lower().startswith("mailto:"):
                self.anchor = (unquote(url[7:].partition("?")[0]), [])

    def handle_endtag(self, tag):
        if self.hidden == tag:
            self.hidden = ""
            if self.script is not None:
                self.jsonld.append("".join(self.script))
                self.script = None
        elif tag == "a" and self.anchor:
            email, label = self.anchor
            self.mail.append((email, " ".join(label)))
            self.anchor = None

    def handle_data(self, value):
        if self.script is not None:
            self.script.append(value)
        if self.hidden:
            return
        if self.anchor is not None:
            self.anchor[1].append(value)
        self.visible.append(value)


def plain(value, limit=4000):
    if not isinstance(value, str):
        return ""
    if "<" in value and ">" in value:
        parser = Page()
        parser.feed(value[:100_000])
        value = " ".join(parser.visible)
    return " ".join(value.split())[:limit]


def published(value):
    try:
        if isinstance(value, int) and not isinstance(value, bool):
            return datetime.fromtimestamp(value / 1000, UTC).date()
        if isinstance(value, str):
            try:
                return date.fromisoformat(value[:10])
            except ValueError:
                return parsedate_to_datetime(value).date()
    except (ValueError, TypeError, OverflowError, OSError):
        return None
    return None


def arrangement(value):
    return {
        "remote": "remote",
        "telecommute": "remote",
        "hybrid": "hybrid",
        "on-site": "on_site",
        "onsite": "on_site",
        "on site": "on_site",
    }.get(plain(value).casefold())


def explicit_requirements(description):
    fields = {}
    for name, label in (
        ("required_skills", "required skills"),
        ("preferred_skills", "preferred skills"),
    ):
        match = re.search(rf"\b{label}\s*:\s*([^.;]{{1,180}})", description, re.I)
        if match:
            fields[name] = [item.strip() for item in match[1].split(",") if item.strip()][:20]
    experience = re.search(
        r"\b\d{1,2}(?:[-–]\d{1,2}|\+)?\s+years?\s+of experience\b", description, re.I
    )
    if experience:
        fields["experience"] = experience[0]
    if re.search(
        r"\b(fresh graduates welcome|freshers welcome|no prior experience required)\b",
        description,
        re.I,
    ):
        fields["fresher"] = True
    elif re.search(
        r"\b(fresh graduates are not eligible|freshers are not eligible)\b", description, re.I
    ):
        fields["fresher"] = False
    return fields


def proposal(kind, model, fields, *, key="", excerpt="", verification="officially_published"):
    try:
        item = model.model_validate(fields)
    except ValidationError:
        return None
    return {
        "kind": kind,
        "facts": item.model_dump(mode="json"),
        "key": key,
        "excerpt": plain(excerpt, 800),
        "verification": verification,
    }


def job_board(kind, value):
    if kind == "lever":
        items = value
    else:
        items = value.get("jobs") if isinstance(value, dict) else None
    if not isinstance(items, list):
        raise PublicFetchError("invalid_response")
    for item in items[:MAX_ITEMS]:
        if not isinstance(item, dict):
            continue
        categories = item.get("categories") if isinstance(item.get("categories"), dict) else {}
        place = item.get("location")
        if isinstance(place, dict):
            place = place.get("name")
        fields = {
            "title": plain(item.get("title") or item.get("text"), 200),
            "location": plain(place or categories.get("location"), 200),
            "employment": plain(item.get("employmentType") or categories.get("commitment"), 200),
            "description": plain(
                item.get("descriptionPlain") or item.get("description") or item.get("content")
            ),
            "application_url": item.get("applyUrl")
            or item.get("absolute_url")
            or item.get("hostedUrl"),
            "published": published(
                item.get("publishedAt") or item.get("first_published") or item.get("createdAt")
            ),
            "arrangement": arrangement(item.get("workplaceType"))
            or ("remote" if item.get("isRemote") is True else None),
            "vacancy": "confirmed",
        }
        compensation = item.get("compensation")
        if isinstance(compensation, dict):
            fields["salary"] = plain(compensation.get("compensationTierSummary"), 200)
        salary_range = item.get("salaryRange")
        if isinstance(salary_range, dict) and not fields.get("salary"):
            fields["salary"] = plain(
                " ".join(
                    str(salary_range[key])
                    for key in ("currency", "min", "max", "interval")
                    if isinstance(salary_range.get(key), (str, int, float))
                ),
                200,
            )
        fields.update(explicit_requirements(fields["description"]))
        if item.get("isListed") is False:
            continue
        key = item.get("id") or item.get("jobUrl")
        yield proposal(
            "jobs",
            Job,
            fields,
            key=str(key)[:255] if key else "",
            excerpt=fields["title"] + " — " + fields["description"],
        )


def structured_objects(raw):
    queue = [raw]
    for _ in range(200):
        if not queue:
            return
        item = queue.pop()
        if isinstance(item, list):
            queue.extend(reversed(item[:100]))
        elif isinstance(item, dict):
            if "@graph" in item:
                queue.append(item["@graph"])
            yield item


def schema_job(item, url):
    address = item.get("jobLocation")
    if isinstance(address, list):
        address = next(iter(address), None)
    address = address.get("address") if isinstance(address, dict) else {}
    address = address if isinstance(address, dict) else {}
    start = published(item.get("datePosted"))
    expires = published(item.get("validThrough"))
    salary = item.get("baseSalary")
    amount = salary.get("value") if isinstance(salary, dict) else None
    stated_salary = " ".join(
        str(amount.get(k, ""))
        for k in ("minValue", "maxValue", "value", "unitText")
        if isinstance(amount, dict) and isinstance(amount.get(k), (str, int, float))
    )
    skills = item.get("skills")
    fields = {
        "title": plain(item.get("title"), 200),
        "published": start,
        "location": plain(address.get("addressLocality"), 200),
        "description": plain(item.get("description")),
        "employment": plain(item.get("employmentType"), 200),
        "experience": plain(item.get("experienceRequirements"), 200),
        "salary": plain(
            (plain(salary.get("currency"), 12) + " " + stated_salary) if stated_salary else salary,
            200,
        )
        if isinstance(salary, dict)
        else plain(salary, 200),
        "required_skills": [plain(value, 200) for value in skills[:20] if plain(value)]
        if isinstance(skills, list)
        else [],
        "arrangement": arrangement(item.get("jobLocationType")),
        "application_url": urljoin(url, item["url"]) if isinstance(item.get("url"), str) else url,
        "vacancy": "outdated" if expires and expires < datetime.now(UTC).date() else "unverified",
    }
    return proposal("jobs", Job, fields, excerpt=fields["title"] + " — " + fields["description"])


def professional_email(email, website):
    if not isinstance(email, str):
        return None
    email = email.removeprefix("mailto:").strip()
    host = email.rpartition("@")[2].casefold()
    root = domain(website)
    return email if host == root or host.endswith("." + root) else None


def public_page(page, company):
    parser = Page()
    parser.feed(page.body.decode("utf-8-sig", errors="replace"))
    official = domain(company["website"]) == domain(page.url)
    verification = "officially_published" if official else "public_professional_source"
    for block in parser.jsonld[:30]:
        try:
            value = json.loads(block)
        except (ValueError, RecursionError):
            continue
        for item in structured_objects(value):
            kinds = item.get("@type")
            kinds = kinds if isinstance(kinds, list) else [kinds]
            if "JobPosting" in kinds:
                yield schema_job(item, page.url)
            if official and "Organization" in kinds:
                address = item.get("address")
                location = address.get("addressLocality") if isinstance(address, dict) else address
                careers = item.get("careerPage")
                fields = {
                    "name": plain(item.get("name"), 200),
                    "website": company["website"],
                    "industry": plain(item.get("industry"), 200),
                    "description": plain(item.get("description")),
                    "location": plain(location, 200),
                    "founded": plain(item.get("foundingDate"), 200),
                    "careers": urljoin(page.url, careers) if isinstance(careers, str) else None,
                }
                yield proposal(
                    "companies",
                    Company,
                    fields,
                    excerpt=fields["name"] + " — " + fields["description"],
                )
            if official and "Person" in kinds and ROLE.search(plain(item.get("jobTitle"))):
                contact = {
                    "name": plain(item.get("name"), 200),
                    "designation": plain(item.get("jobTitle"), 200),
                    "email": professional_email(item.get("email"), company["website"]),
                    "profile_url": urljoin(page.url, item["url"])
                    if isinstance(item.get("url"), str)
                    else None,
                    "channel": page.url,
                }
                yield proposal(
                    "contacts",
                    Contact,
                    contact,
                    excerpt=" — ".join(
                        value
                        for value in (contact["name"], contact["designation"], contact["email"])
                        if value
                    ),
                    verification=verification,
                )
    on_recruitment_page = re.search(
        r"career|recruit|hiring|jobs|talent", urlsplit(page.url).path, re.I
    )
    if official:
        for email, label in parser.mail[:50]:
            if (
                professional_email(email, company["website"])
                and INBOX.fullmatch(email.partition("@")[0])
                and (on_recruitment_page or ROLE.search(label))
            ):
                contact = {"name": "Recruitment inbox", "email": email, "channel": page.url}
                yield proposal(
                    "contacts",
                    Contact,
                    contact,
                    excerpt=label + " " + email,
                    verification=verification,
                )
    for text in parser.visible[:4000]:
        yield signal(plain(text, 800), verification)


def signal(text, verification):
    if not text or NEGATION.search(text):
        return None
    if UNVERIFIED.search(text):
        kind = "unverified_lead"
        verification = "unverified"
        explanation = "The source reports possible recruiting without direct confirmation."
    elif HIRING.search(text):
        kind = "explicit_hiring_signal"
        explanation = (
            "The announcement explicitly mentions recruiting; a specific vacancy was not verified."
        )
    elif POTENTIAL.search(text):
        kind = "potential_opportunity"
        explanation = (
            "The source describes expansion or team growth. It does not establish a vacancy."
        )
    else:
        return None
    return proposal(
        "opportunities",
        Opportunity,
        {
            "title": text[:200],
            "category": kind,
            "explanation": explanation,
            "next_action": "Review the original announcement and check the company careers page.",
        },
        excerpt=text,
        verification=verification,
    )


def feed(page, company):
    root = fromstring(page.body, forbid_dtd=True)
    if root.tag.rsplit("}", 1)[-1] not in {"rss", "feed"}:
        raise PublicFetchError("invalid_response")
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] in {"item", "entry"}:
            values = {node.tag.rsplit("}", 1)[-1]: node.text for node in element}
            text = (
                plain(values.get("title"), 400)
                + " "
                + plain(values.get("description") or values.get("summary"), 400)
            )
            if domain(page.url) != domain(company["website"]) and not re.search(
                rf"(?<!\w){re.escape(company['name'])}(?!\w)",
                text,
                re.I,
            ):
                continue
            result = signal(text, "public_professional_source")
            if result:
                result["facts"]["published"] = (
                    value.isoformat()
                    if (value := published(values.get("published") or values.get("pubDate")))
                    else None
                )
            yield result


def parse_source(kind: str, page: FetchedPage, company: dict) -> list[dict]:
    try:
        media = (page.content_type or "").partition(";")[0].strip().lower()
        if kind in {"greenhouse", "lever", "ashby"}:
            if media != "application/json":
                raise PublicFetchError("content_type")
            parsed = job_board(kind, json.loads(page.body))
        elif kind == "public_feed":
            parsed = feed(page, company)
        else:
            if media not in {"text/html", "application/xhtml+xml"}:
                raise PublicFetchError("content_type")
            parsed = public_page(page, company)
        result = []
        for item in parsed:
            if item is not None:
                result.append(item)
            if len(result) >= MAX_ITEMS:
                break
        return result
    except (ValueError, RecursionError, SyntaxError) as exc:
        if isinstance(exc, PublicFetchError):
            raise
        raise PublicFetchError("invalid_response") from None
