"""Extract plain text from uploaded knowledge-base documents.

Supported formats: PDF (.pdf), Word (.docx), plain text (.txt) and Markdown (.md).
Every failure raises DocumentParseError with a message that is safe to show to the user.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import PurePosixPath

from docx import Document as DocxDocument
from pypdf import PdfReader
from pypdf.errors import PdfReadError

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
SUPPORTED_TYPES = ("pdf", "docx", "txt", "md")


class DocumentParseError(ValueError):
    """The uploaded file cannot be turned into usable text."""


@dataclass(frozen=True)
class ExtractedDocument:
    document_type: str
    text: str


def document_type_for(filename: str | None) -> str:
    suffix = PurePosixPath(filename or "").suffix.lower().lstrip(".")
    if suffix not in SUPPORTED_TYPES:
        raise DocumentParseError(
            "Unsupported file type. Upload a PDF, DOCX, TXT or Markdown file."
        )
    return suffix


def _pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise DocumentParseError("Password-protected PDFs cannot be read. Remove the password and upload again.")
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except DocumentParseError:
        raise
    except (PdfReadError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise DocumentParseError("The PDF file could not be read. Check that it is not damaged.") from exc


def _docx_text(data: bytes) -> str:
    try:
        document = DocxDocument(io.BytesIO(data))
    except Exception as exc:  # python-docx raises several exception types for damaged packages
        raise DocumentParseError("The DOCX file could not be read. Check that it is not damaged.") from exc
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append("\t".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def _plain_text(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentParseError("Text files must be UTF-8 encoded.") from exc


def extract_text(filename: str | None, data: bytes) -> ExtractedDocument:
    """Return the document type and its normalised text. Raises DocumentParseError on any failure."""
    if not data:
        raise DocumentParseError("The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentParseError("The file is larger than the 10 MB limit.")

    document_type = document_type_for(filename)
    if document_type == "pdf":
        raw = _pdf_text(data)
    elif document_type == "docx":
        raw = _docx_text(data)
    else:
        raw = _plain_text(data)

    text = "\n".join(line.rstrip() for line in raw.replace("\r\n", "\n").split("\n")).strip()
    if not text:
        raise DocumentParseError(
            "No readable text was found in the file. Scanned or image-only documents are not supported."
        )
    return ExtractedDocument(document_type=document_type, text=text)
