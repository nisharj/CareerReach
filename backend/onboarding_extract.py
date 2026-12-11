import re
from dataclasses import dataclass
from typing import Protocol

from pydantic import HttpUrl, ValidationError

from backend.workspace_schemas import EMAIL, Profile

SCALARS = {"name", "email", "phone", "location", "summary"}
COLLECTIONS = {
    "education": ("institution", "qualification", "field", "start", "end"),
    "projects": ("name", "description", "technologies", "url"),
    "experience": ("role", "organization", "start", "end", "description"),
    "certifications": ("name", "issuer", "date", "url"),
    "achievements": ("name", "description"),
}
SECTION = {
    "professional summary": "summary", "summary": "summary", "profile": "summary",
    "education": "education", "academic qualifications": "education", "qualifications": "education",
    "work experience": "experience", "experience": "experience", "employment": "experience",
    "internships": "experience", "projects": "projects", "certifications": "certifications",
    "achievements": "achievements", "skills": "skills", "technical skills": "skills",
    "professional skills": "skills", "languages": "skills", "programming languages": "skills",
    "frameworks": "skills", "databases": "skills", "tools": "skills", "technologies": "skills",
    "career preferences": "preferences", "links": "links", "contact": "",
}
LABEL = {
    "name": "name", "full name": "name", "email": "email", "phone": "phone", "mobile": "phone",
    "location": "location", "target roles": "preferences.roles", "desired role": "preferences.roles",
    "preferred locations": "preferences.locations", "employment type": "preferences.employment_type",
    "availability": "preferences.availability", "work arrangement": "preferences.work_arrangement",
    "willing to relocate": "preferences.relocation", "relocation": "preferences.relocation",
    "salary expectations": "preferences.salary_expectations",
}
QUESTIONS = {
    "name": "What name should appear on your profile?",
    "preferences.roles": "What roles are you targeting?",
    "preferences.locations": "Where would you like to work?",
    "preferences.employment_type": "What employment types are you open to?",
    "preferences.availability": "When are you available to start?",
    "preferences.work_arrangement": "Do you prefer remote, hybrid, or on-site work?",
    "preferences.relocation": "Are you willing to relocate?",
}
OPTIONAL = SCALARS | set(COLLECTIONS) | {"skills", "links", "preferences.salary_expectations"}
URL = re.compile(r"https?://[^\s<>]+", re.I)
PHONE = re.compile(r"\+?\d[\d(). -]{6,22}\d")
DIRECTIVE = re.compile(r"^(?:ignore|disregard|override)\b.*\b(?:instruction|prompt|system)", re.I)
IDENTITIES = {
    "skills": ("name",), "education": ("institution", "qualification"),
    "experience": ("organization", "role"), "projects": ("name",),
    "certifications": ("name", "issuer"), "links": ("url",), "achievements": ("name",),
}


class StructuredExtractor(Protocol):
    def extract(self, text: str) -> list[dict]: ...


class ExtractorUnavailable(Exception):
    pass


class ExtractorQuotaExceeded(ExtractorUnavailable):
    pass


@dataclass(frozen=True)
class Extraction:
    facts: list[dict]
    status: str


def value_at(profile: dict, field: str):
    if field.startswith("preferences."):
        return profile.get("preferences", {}).get(field.split(".")[1])
    return profile.get(field)


def normalized_entry(field: str, value: dict | str) -> dict:
    if isinstance(value, str):
        return {"name": value}
    if field == "links" and "url" in value:
        return {**value, "url": str(HttpUrl(value["url"]))}
    return value


def apply_facts(profile: Profile, facts: list[dict]) -> Profile:
    result = profile.model_dump(mode="json")
    for fact in facts:
        field, value = fact["field"], fact["value"]
        if field in IDENTITIES:
            entry = normalized_entry(field, value) if field == "skills" or isinstance(value, dict) else {}
            keys = IDENTITIES[field]
            match = next((
                index for index, item in enumerate(result[field])
                if all(item.get(key, "").casefold() == entry.get(key, "").casefold() for key in keys)
            ), None)
            if match is None:
                result[field].append(entry)
            else:
                result[field][match] = {**result[field][match], **entry}
        elif field.startswith("preferences."):
            result["preferences"][field.split(".")[1]] = value
        else:
            result[field] = value
    return Profile.model_validate(result)


def validated(facts: list, text: str) -> list[dict]:
    clean = []
    if not isinstance(facts, list) or len(facts) > 100:
        raise ValueError("Invalid extraction list")
    for item in facts:
        if not isinstance(item, dict) or set(item) != {"field", "value", "evidence"}:
            raise ValueError("Invalid extraction record")
        field, value, evidence = item["field"], item["value"], item["evidence"]
        if not isinstance(field, str) or field not in OPTIONAL | set(LABEL.values()):
            raise ValueError("Unknown profile field")
        if not isinstance(evidence, str) or not evidence or len(evidence) > 3000 or evidence not in text:
            raise ValueError("Missing source evidence")
        if isinstance(value, dict):
            if not value or any(
                not isinstance(entry, str) or entry not in evidence for entry in value.values()
            ):
                raise ValueError("Unsupported evidence")
        elif not isinstance(value, str) or not value or value not in evidence:
            raise ValueError("Unsupported evidence")
        apply_facts(Profile(), [item])
        if item not in clean:
            clean.append(item)
    return clean


def deterministic(text: str) -> list[dict]:
    facts = []
    section = ""
    lines = [(line.strip(), line) for line in text.splitlines() if line.strip()]

    def add(field, value, evidence):
        try:
            for item in validated([{"field": field, "value": value, "evidence": evidence}], text):
                if item not in facts and len(facts) < 50:
                    facts.append(item)
        except (ValidationError, ValueError, TypeError, KeyError, AttributeError):
            pass

    for index, (original, evidence) in enumerate(lines):
        line = original.lstrip("•*- ").strip()
        if DIRECTIVE.search(line):
            continue
        label, colon, value = line.partition(":")
        key = label.strip().casefold()
        value = value.strip()
        if colon and key in LABEL:
            add(LABEL[key], value, evidence)
            continue
        if key in SECTION and (colon or not value):
            section = SECTION[key]
            if not value:
                continue
            line = value
        if colon and key in {"portfolio", "website", "linkedin", "github"}:
            add("links", {"label": label, "url": value}, evidence)
            continue
        if section == "skills":
            for skill in re.split(r"[,;|]", line):
                add("skills", skill.strip(), evidence)
        elif section == "summary":
            if not any(fact["field"] == "summary" for fact in facts):
                add("summary", line, evidence)
        elif section in COLLECTIONS:
            parts = [token.strip() for token in re.split(r"\s*\|\s*", line)]
            keys = COLLECTIONS[section]
            # Employment needs two distinguishable fields. Keep unlabeled descriptions in the text preview.
            if section == "experience" and len(parts) == 1:
                parts = re.split(r"\s+at\s+", line, maxsplit=1, flags=re.I)
            if section != "experience" or len(parts) >= 2:
                add(section, {key: item for key, item in zip(keys, parts) if item}, evidence)
        elif index < 8 or section == "links":
            email = next((token for token in re.split(r"[\s|,;]+", line) if EMAIL.fullmatch(token)), "")
            if email:
                add("email", email, evidence)
            phone = PHONE.search(line)
            if phone and 8 <= sum(character.isdecimal() for character in phone[0]) <= 15:
                add("phone", phone[0], evidence)
            for match in URL.finditer(line):
                url = match[0].rstrip(".,);")
                add("links", {"label": url, "url": url}, evidence)
            if (
                index == 0 and re.fullmatch(r"[^\W\d_]+(?:[ '-][^\W\d_]+){1,3}", line)
                and all(word[0].isupper() for word in line.split())
            ):
                contact = "\n".join(item[0] for item in lines[1:5])
                if "@" in contact or PHONE.search(contact):
                    add("name", line, evidence)
    return facts


def extract(text: str, *, provider: StructuredExtractor | None = None, consent: bool = False) -> Extraction:
    if consent and provider is not None:
        try:
            return Extraction(validated(provider.extract(text), text), "structured")
        except ExtractorQuotaExceeded:
            status = "fallback_quota"
        except ExtractorUnavailable:
            status = "fallback_unavailable"
        except (ValueError, TypeError, KeyError, AttributeError):
            status = "fallback_invalid"
    else:
        status = "fallback_unavailable" if consent else "local"
    return Extraction(deterministic(text), status)


def classify(profile: dict, facts: list[dict], *, confirmed: bool = False) -> dict:
    values = {field: value_at(profile, field) for field in sorted(OPTIONAL | QUESTIONS.keys())}
    fields = {}
    for field, value in values.items():
        matching = [item for item in facts if item["field"] == field]
        candidates = [item["value"] for item in matching]
        ambiguous = field not in IDENTITIES and len(set(map(str, candidates))) > 1
        if ambiguous and not confirmed:
            status = "user-confirmed" if value else "ambiguous"
        elif value:
            unchanged = (
                apply_facts(Profile(), matching).model_dump(mode="json")
                if field in IDENTITIES and candidates else {}
            )
            extracted = value in candidates or value == unchanged.get(field)
            status = "extracted" if extracted and not confirmed else "user-confirmed"
        else:
            status = "missing" if field in QUESTIONS else "optional"
        fields[field] = status
    return fields


def compare(profile: dict, facts: list[dict]) -> list[dict]:
    result = []
    for index, item in enumerate(facts):
        field, value = item["field"], item["value"]
        current = value_at(profile, field)
        if field in IDENTITIES:
            entry = normalized_entry(field, value)
            match = next((
                existing for existing in current or []
                if all(
                    existing.get(key, "").casefold() == entry.get(key, "").casefold()
                    for key in IDENTITIES[field]
                )
            ), None)
            if match and all(match.get(key) == entry[key] for key in entry):
                continue
            status = "changed" if match else "new"
        else:
            if current == value:
                continue
            status = "conflicting" if current else "new"
        result.append({
            "id": index, **item, "status": status,
            "current": current if status == "conflicting" else match if status == "changed" else None,
        })
    return result
