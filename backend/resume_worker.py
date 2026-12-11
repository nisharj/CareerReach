import subprocess
import sys
from threading import BoundedSemaphore

from pypdf import filters

from backend.resume_extract import MAX_FILE, DocumentError, DocumentTooLarge, extract_text

workers = BoundedSemaphore(2)
TIME_LIMIT = 12
MAX_PDF_STREAM = 8 * 1024 * 1024


def extract_document(contents: bytes, extension: str) -> str:
    with workers:
        try:
            result = subprocess.run(
                [sys.executable, "-m", "backend.resume_worker", extension],
                input=contents, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                timeout=TIME_LIMIT, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (subprocess.TimeoutExpired, OSError):
            raise DocumentError("CareerReach could not extract text within the processing limit.") from None
    if result.returncode == 2:
        raise DocumentTooLarge(result.stdout.decode("utf-8"))
    if result.returncode == 1:
        raise DocumentError(result.stdout.decode("utf-8"))
    if result.returncode != 0:
        raise DocumentError("CareerReach could not read this document.")
    return result.stdout.decode("utf-8")


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in {".pdf", ".docx"}:
        return 3
    filters.ZLIB_MAX_OUTPUT_LENGTH = MAX_PDF_STREAM
    filters.LZW_MAX_OUTPUT_LENGTH = MAX_PDF_STREAM
    filters.RUN_LENGTH_MAX_OUTPUT_LENGTH = MAX_PDF_STREAM
    filters.MAX_ARRAY_BASED_STREAM_OUTPUT_LENGTH = MAX_PDF_STREAM
    filters.MAX_DECLARED_STREAM_LENGTH = MAX_PDF_STREAM
    try:
        value = extract_text(sys.stdin.buffer.read(MAX_FILE + 1), sys.argv[1])
    except DocumentTooLarge as exc:
        sys.stdout.buffer.write(str(exc).encode("utf-8"))
        return 2
    except DocumentError as exc:
        sys.stdout.buffer.write(str(exc).encode("utf-8"))
        return 1
    sys.stdout.buffer.write(value.encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
