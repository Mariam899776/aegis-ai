"""Upload validation.

The extension is a claim; the bytes are evidence. A file is accepted only when
the content actually matches an allowed format, and the sniffed format - not the
filename - decides which parser runs. A renamed executable, a zip that is not an
Office document, or a text file with a NUL byte is refused before anything is
written to disk.

Rejections raise before storage, so a refused upload leaves nothing behind.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app.core.errors import BadRequestError, PayloadTooLargeError

PDF_MAGIC = b"%PDF-"
ZIP_MAGIC = b"PK\x03\x04"

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".csv", ".txt"}


class UnsupportedFileTypeError(BadRequestError):
    status_code = 415
    code = "unsupported_file_type"
    message = "That file type is not supported. Upload a PDF, DOCX, XLSX, CSV or TXT file."


@dataclass(frozen=True)
class DetectedFile:
    kind: str  # pdf | docx | xlsx | csv | txt
    extension: str


def _is_office_zip(data: bytes, member_prefix: str) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile:
        return False
    return "[Content_Types].xml" in names and any(name.startswith(member_prefix) for name in names)


def _looks_like_text(data: bytes) -> bool:
    if b"\x00" in data[:4096]:
        return False
    for encoding in ("utf-8-sig", "utf-8", "cp1256", "latin-1"):
        try:
            data.decode(encoding)
            return True
        except UnicodeDecodeError:
            continue
    return False


def detect(data: bytes, filename: str) -> DetectedFile:
    """Identify the real format from the bytes and confirm the name agrees."""
    if not data:
        raise UnsupportedFileTypeError("The file is empty.")

    suffix = Path(filename).suffix.lower()

    if data.startswith(PDF_MAGIC):
        detected = "pdf"
    elif data.startswith(ZIP_MAGIC):
        if _is_office_zip(data, "word/"):
            detected = "docx"
        elif _is_office_zip(data, "xl/"):
            detected = "xlsx"
        else:
            raise UnsupportedFileTypeError("That archive is not a DOCX or XLSX document.")
    elif _looks_like_text(data):
        detected = "csv" if suffix == ".csv" else "txt"
    else:
        raise UnsupportedFileTypeError("The file's contents do not match any supported format.")

    expected = {"pdf": ".pdf", "docx": ".docx", "xlsx": ".xlsx", "csv": ".csv", "txt": ".txt"}[
        detected
    ]
    if suffix not in ALLOWED_EXTENSIONS:
        raise UnsupportedFileTypeError(
            f"{suffix or 'No'} extension is not allowed. Use PDF, DOCX, XLSX, CSV or TXT."
        )
    # A CSV/TXT pair is the same bytes; every other mismatch is a renamed file.
    if suffix != expected and {suffix, expected} != {".csv", ".txt"}:
        raise UnsupportedFileTypeError(
            f"The file is named {suffix} but its contents are {detected.upper()}."
        )
    return DetectedFile(kind=detected, extension=expected)


def enforce_size(data: bytes, max_bytes: int) -> None:
    if len(data) > max_bytes:
        raise PayloadTooLargeError(
            f"The file is larger than the {max_bytes // (1024 * 1024)} MB limit."
        )
