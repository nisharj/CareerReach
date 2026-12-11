import io
import re
import unicodedata
from pathlib import PureWindowsPath
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from pypdf import PdfReader
from pypdf.errors import PdfReadError

MAX_FILE = 8 * 1024 * 1024
MAX_TEXT = 200_000
MAX_XML = 2 * 1024 * 1024
MAX_UNPACKED = 32 * 1024 * 1024
MAX_PAGES = 40
MIME = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CONTENT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
RELATIONSHIPS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
OFFICE_DOCUMENT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
DOC_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"


class DocumentError(ValueError):
    pass


class DocumentTooLarge(DocumentError):
    pass


def document_filename(name: str) -> tuple[str, str]:
    name = unicodedata.normalize("NFC", name)
    path = PureWindowsPath(name)
    extension = path.suffix.casefold()
    if (
        not name or len(name) > 160 or name != name.strip(" .")
        or name.startswith(".") or path.is_reserved()
        or any(
            character in '<>:"/\\|?*' or unicodedata.category(character).startswith("C")
            for character in name
        )
        or extension not in MIME
    ):
        raise DocumentError("Choose a PDF or DOCX with a valid filename.")
    return name, extension


def read_xml(archive: ZipFile, name: str):
    if archive.getinfo(name).file_size > MAX_XML:
        raise DocumentTooLarge("A DOCX XML part is too large.")
    with archive.open(name) as stream:
        content = stream.read(MAX_XML + 1)
    if len(content) > MAX_XML:
        raise DocumentTooLarge("A DOCX XML part is too large.")
    return fromstring(content, forbid_dtd=True)


def docx_text(contents: bytes) -> str:
    if not contents.startswith(b"PK\x03\x04"):
        raise DocumentError("The file contents do not match DOCX.")
    with ZipFile(io.BytesIO(contents)) as archive:
        files = archive.infolist()
        if len(files) > 512 or sum(item.file_size for item in files) > MAX_UNPACKED:
            raise DocumentTooLarge("The expanded DOCX exceeds the permitted size.")
        names = {item.filename for item in files}
        if len(names) != len(files) or any(
            re.search(r"(^|/)\.\.?(/|$)|^/|[:\\]", item.filename)
            or item.flag_bits & 1 for item in files
        ):
            raise DocumentError("The DOCX contains invalid package entries.")
        types = read_xml(archive, "[Content_Types].xml")
        relationships = read_xml(archive, "_rels/.rels")
        if types.tag != CONTENT + "Types" or not any(
            part.get("PartName") == "/word/document.xml" and part.get("ContentType") == DOC_MAIN
            for part in types.findall(CONTENT + "Override")
        ):
            raise DocumentError("The file is not a supported Word document.")
        if relationships.tag != RELATIONSHIPS + "Relationships" or not any(
            relation.get("Type") == OFFICE_DOCUMENT
            and relation.get("Target") in {"word/document.xml", "/word/document.xml"}
            and relation.get("TargetMode", "Internal") == "Internal"
            for relation in relationships.findall(RELATIONSHIPS + "Relationship")
        ):
            raise DocumentError("The DOCX has no supported document relationship.")
        root = read_xml(archive, "word/document.xml")
        body = root.find(WORD + "body")
        if root.tag != WORD + "document" or body is None:
            raise DocumentError("The DOCX document XML is malformed.")
        separators = {WORD + "tab": "\t", WORD + "br": "\n", WORD + "cr": "\n"}
        return "\n".join(
            "".join(node.text or "" if node.tag == WORD + "t" else separators.get(node.tag, "")
                    for node in paragraph.iter())
            for paragraph in body.iter(WORD + "p")
        )


def pdf_text(contents: bytes) -> str:
    if not re.match(rb"%PDF-[12]\.\d[\r\n]", contents):
        raise DocumentError("The file contents do not match PDF.")
    reader = PdfReader(io.BytesIO(contents), strict=True)
    if reader.is_encrypted:
        raise DocumentError("Password-protected PDF files are unsupported.")
    if not 1 <= len(reader.pages) <= MAX_PAGES:
        raise DocumentError(f"Choose a PDF with between 1 and {MAX_PAGES} pages.")
    pages = []
    characters = 0
    for page in reader.pages:
        value = page.extract_text()
        characters += len(value)
        if characters > MAX_TEXT:
            raise DocumentTooLarge("The document contains too much text.")
        pages.append(value)
    return "\n\n".join(pages)


def extract_text(contents: bytes, extension: str) -> str:
    if not contents:
        raise DocumentError("Choose a nonempty resume.")
    if len(contents) > MAX_FILE:
        raise DocumentTooLarge("Resumes can be up to 8 MiB.")
    try:
        value = pdf_text(contents) if extension == ".pdf" else docx_text(contents)
    except DocumentError:
        raise
    except (PdfReadError, BadZipFile, DefusedXmlException, SyntaxError, ValueError,
            KeyError, TypeError, OSError, RuntimeError, OverflowError, IndexError):
        raise DocumentError("CareerReach could not read this document.") from None
    if len(value) > MAX_TEXT:
        raise DocumentTooLarge("The document contains too much text.")
    return "".join(
        character for character in value if character in "\n\t" or unicodedata.category(character)[0] != "C"
    ).strip()
