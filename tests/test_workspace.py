import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from alembic import command
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import text
from starlette.requests import Request

from backend.app import create_app
from backend.config import Settings
from backend.database import Database, SystemSetting
from backend.resume_extract import MAX_FILE, MAX_XML, DocumentError, extract_text
from backend.runtime import browser_grant

ORIGIN = "http://127.0.0.1:8765"
SECRET = "25" * 32
PREFIX = "/api/v1"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(state_dir=tmp_path / "state", workspace_dir=tmp_path / "workspace")


def bootstrap(client: TestClient) -> dict:
    response = client.post(PREFIX + "/session", headers={
        "Origin": ORIGIN, "X-CareerReach-Client": "dashboard", "X-CareerReach-Launch": browser_grant(SECRET),
    })
    assert response.status_code == 200
    payload = response.json()["data"]
    return {
        "Origin": ORIGIN, "X-CareerReach-Session": payload["session_token"],
        "X-CareerReach-CSRF": payload["csrf_token"],
    }


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings, instance_secret=SECRET), base_url=ORIGIN) as instance:
        instance.headers.update(bootstrap(instance))
        yield instance


def make_docx(*lines, extra=None, document=None) -> bytes:
    parts = {
        "[Content_Types].xml": (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '</Types>'
        ),
        "_rels/.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="word/document.xml" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"/>'
            '</Relationships>'
        ),
        "word/document.xml": document or (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            + "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in lines) + "</w:body></w:document>"
        ),
        **(extra or {}),
    }
    stream = io.BytesIO()
    with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
        for name, value in parts.items():
            archive.writestr(name, value)
    return stream.getvalue()


def make_pdf(value="Skills: Python") -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    resources = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }),
        }),
    })
    page[NameObject("/Resources")] = resources
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 40 740 Td ({value}) Tj ET".encode("ascii"))
    page.replace_contents(stream)
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


def upload(client, filename, contents, **headers):
    return client.post(PREFIX + "/resumes", content=contents, headers={
        "Content-Type": "application/octet-stream",
        "X-CareerReach-Filename": quote(filename, safe=""),
        **headers,
    })


def test_private_endpoints_and_csrf(settings):
    with TestClient(create_app(settings, instance_secret=SECRET), base_url=ORIGIN) as client:
        for headers in (
            {"Origin": ORIGIN, "X-CareerReach-Client": "dashboard", "Sec-Fetch-Site": "same-origin"},
            {"Origin": ORIGIN, "X-CareerReach-Client": "dashboard", "X-CareerReach-Launch": "0" * 64},
            {"Origin": "http://127.0.0.1:9000", "X-CareerReach-Launch": browser_grant(SECRET)},
        ):
            assert client.post(PREFIX + "/session", headers=headers).status_code == 403
        for path in ("/profile", "/resumes", "/resumes/missing", "/resumes/missing/download"):
            assert client.get(PREFIX + path).status_code == 401
        token = bootstrap(client)
        no_csrf = {key: value for key, value in token.items() if key != "X-CareerReach-CSRF"}
        update = client.put(PREFIX + "/profile", headers=no_csrf, json={"profile": {}, "revision": None})
        assert update.status_code == 403
        assert len(client.get(PREFIX + "/health", headers={"X-CareerReach-Challenge": "0" * 32})
                   .json()["data"]["proof"]) == 64


def test_profile_crud_and_validation(client):
    route = PREFIX + "/profile"
    assert client.get(route).json()["data"]["profile"] is None
    profile = {
        "name": "Sample Candidate", "email": "candidate@example.test", "phone": "+1 555 0100",
        "education": [{"institution": "Sample College", "qualification": "BS"}],
        "skills": [{"name": "Python", "level": "Intermediate"}],
        "projects": [{"name": "Sample", "url": "https://example.test/project"}],
        "experience": [{"organization": "Sample Studio", "role": "Intern"}],
        "certifications": [{"name": "Sample Certificate"}],
        "links": [{"label": "Portfolio", "url": "https://example.test"}],
        "preferences": {"roles": "Software Engineer", "locations": "Remote"},
    }
    original = client.put(route, json={"profile": profile, "revision": None})
    assert original.status_code == 200
    saved = original.json()["data"]
    assert saved["profile"]["education"][0]["institution"] == "Sample College"
    profile["email"] = "bad-email"
    invalid = client.put(route, json={"profile": profile, "revision": saved["revision"]})
    assert invalid.status_code == 422
    assert "bad-email" not in invalid.text
    profile["email"] = ""
    assert client.put(route, json={"profile": profile, "revision": None}).status_code == 409
    saved = client.put(route, json={"profile": profile, "revision": saved["revision"]}).json()["data"]
    deleted = client.request("DELETE", route, json={"revision": saved["revision"]})
    assert deleted.json()["data"]["profile"] is None


def test_document_extraction_and_malformed_inputs():
    pdf = make_pdf()
    docx = make_docx("Email: candidate@example.test", "Skills: Python, SQL")
    assert extract_text(pdf, ".pdf") == "Skills: Python"
    assert extract_text(docx, ".docx") == "Email: candidate@example.test\nSkills: Python, SQL"
    assert extract_text(make_docx(), ".docx") == ""
    for contents in (make_docx(extra={"../secret.xml": "x"}), make_docx(document="<broken"),
                     make_docx(document='<!DOCTYPE a [<!ENTITY e "expands">]><a>&e;</a>')):
        with pytest.raises(DocumentError):
            extract_text(contents, ".docx")


@pytest.mark.parametrize("name", ["../escape.pdf", "..\\escape.pdf", "C:\\fake.docx", "NUL.pdf",
                                  "file.pdf:stream", "resume.exe", "resume.pdf ", "resume\x00.pdf"])
def test_upload_rejects_unsafe_filenames(client, name):
    assert upload(client, name, make_pdf()).status_code == 422
    assert client.get(PREFIX + "/resumes").json()["data"]["resumes"] == []


def test_upload_rejects_wrong_content_and_limits(client):
    assert upload(client, "resume.docx", make_pdf()).status_code == 422
    assert upload(client, "resume.pdf", b"%PDF-1.7\nmalformed").status_code == 422
    assert upload(client, "resume.pdf", b"").status_code == 422
    assert upload(client, "resume.pdf", b"a" * (MAX_FILE + 1)).status_code == 413
    chunked = client.post(PREFIX + "/resumes", content=iter([b"x" * MAX_FILE, b"x"]), headers={
        "Content-Type": "application/octet-stream", "X-CareerReach-Filename": "resume.pdf",
    })
    assert chunked.status_code == 413
    assert upload(client, "resume.docx", make_docx("x" * MAX_XML)).status_code == 413
    assert upload(client, "resume.pdf", make_pdf(), **{"Content-Type": "text/plain"}).status_code == 415


def test_upload_disconnected_before_commit(client, monkeypatch):
    async def disconnected(_request):
        return True

    monkeypatch.setattr(Request, "is_disconnected", disconnected)
    response = upload(client, "cancelled.pdf", make_pdf())
    assert response.status_code == 499
    assert client.get(PREFIX + "/resumes").json()["data"]["resumes"] == []


def test_library_review_restart_default_and_delete(settings):
    with TestClient(create_app(settings, instance_secret=SECRET), base_url=ORIGIN) as client:
        client.headers.update(bootstrap(client))
        original = make_docx("Email: candidate@example.test", "Skills: Python, SQL", "Portfolio: https://example.test")
        uploaded = upload(client, "Résumé.docx", original)
        assert uploaded.status_code == 201, uploaded.text
        record = uploaded.json()["data"]
        route = PREFIX + "/resumes/" + record["id"]
        assert upload(client, "copy.docx", original).status_code == 409
        pdf = upload(client, "Second.pdf", make_pdf()).json()["data"]
        assert client.get(PREFIX + "/profile").json()["data"]["profile"] is None
        preview = client.get(route).json()["data"]
        assert "Skills: Python" in preview["text"]
        assert all(item["evidence"] for item in preview["suggestions"])
        assert client.post(route + "/approve", json={"revision": None, "selected": [49]}).status_code == 422
        result = client.post(route + "/approve", json={"revision": None, "selected": [1]})
        assert result.status_code == 200
        saved = result.json()["data"]
        assert [skill["name"] for skill in saved["profile"]["skills"]] == ["Python"]
        assert saved["profile"]["email"] == ""
        assert client.post(route + "/approve", json={"revision": None, "selected": [0]}).status_code == 409
        edit = client.patch(route, json={"title": "Primary CV", "tags": ["Python", "Java"]})
        assert edit.status_code == 200
        assert client.put(PREFIX + "/resumes/" + pdf["id"] + "/default").status_code == 200
        assert client.put(route + "/default").json()["data"]["is_default"] is True
        assert client.get(route + "/download").content == original
        assert client.get(route + "/download").headers["content-disposition"].startswith("attachment;")
        old_headers = dict(client.headers)

    with TestClient(create_app(settings, instance_secret=SECRET), base_url=ORIGIN) as restarted:
        assert restarted.get(PREFIX + "/profile", headers=old_headers).status_code == 401
        restarted.headers.update(bootstrap(restarted))
        assert restarted.get(PREFIX + "/profile").json()["data"]["revision"] == saved["revision"]
        documents = restarted.get(PREFIX + "/resumes").json()["data"]["resumes"]
        assert {entry["title"] for entry in documents} == {"Primary CV", "Second"}
        assert [entry["id"] for entry in documents if entry["is_default"]] == [record["id"]]
        assert restarted.delete(route).status_code == 200
        assert restarted.get(route + "/download").status_code == 404
        assert restarted.get(PREFIX + "/profile").json()["data"]["profile"]["skills"][0]["name"] == "Python"


def test_upgrade_from_phase_one_preserves_settings(settings):
    database = Database(settings.database_path)
    database.path.parent.mkdir(parents=True)
    config = database.migration_config()
    with database.engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        config.attributes["connection"] = connection
        command.upgrade(config, "0001")
        connection.execute(text("INSERT INTO settings (key, value_json) VALUES ('legacy', 'true')"))
    database.migrate()
    with database.transaction() as session:
        assert session.get(SystemSetting, "legacy").value_json == "true"
    assert database.schema_revision() == "0002"
    with database.engine.begin() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        config.attributes["connection"] = connection
        command.downgrade(config, "0001")
    with database.transaction() as session:
        assert session.get(SystemSetting, "legacy").value_json == "true"
    database.engine.dispose()


def test_concurrent_profile_creation_can_only_commit_once(client):
    def write(name):
        return client.put(PREFIX + "/profile", json={"profile": {"name": name}, "revision": None}).status_code

    with ThreadPoolExecutor(2) as executor:
        assert sorted(executor.map(write, ["Applicant One", "Applicant Two"])) == [200, 409]
