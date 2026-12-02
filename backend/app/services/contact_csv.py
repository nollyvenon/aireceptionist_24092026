"""CSV import and export for contacts.

Import: the first row is a header. Only the known columns below are accepted; an unknown column
is an error, so a misspelt header is visible instead of silently dropped. Rows with problems are
reported with their line number and skipped; the valid rows are still imported. Email addresses are
compared case-insensitively to detect duplicates against existing contacts and within the file.

Export: every cell that a spreadsheet could read as a formula (starting with =, +, -, @, tab or
carriage return) is prefixed with an apostrophe, which blocks CSV formula injection.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Iterable

from app.models.models import LeadStatusEnum

MAX_IMPORT_ROWS = 2000
COLUMNS = ("first_name", "last_name", "email", "phone", "job_title", "company", "lead_status", "tags")
REQUIRED_COLUMNS = ("first_name",)
EXPORT_COLUMNS = ("first_name", "last_name", "email", "phone", "job_title", "lead_status", "tags", "is_active", "created_at")
EMAIL_PATTERN = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
MAX_TAGS = 20
MAX_TAG_LENGTH = 50
FIELD_LIMITS = {"first_name": 100, "last_name": 100, "job_title": 100, "phone": 20, "company": 255}


class ImportFormatError(ValueError):
    """The file cannot be read at all: missing required column, unknown column, or too many rows."""


@dataclass
class ParsedRow:
    line: int
    values: dict[str, str | None]
    tags: list[str] = field(default_factory=list)

    @property
    def email(self) -> str | None:
        return self.values.get("email")


@dataclass
class ParseResult:
    rows: list[ParsedRow]
    invalid: list[tuple[int, str]]
    total_rows: int


def _normalise_header(raw: str) -> str:
    return re.sub(r"[\s\-]+", "_", raw.strip().lower())


def _cell(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _validate_row(line: int, cells: dict[str, str | None]) -> tuple[ParsedRow | None, str | None]:
    values: dict[str, str | None] = {}
    for name, limit in FIELD_LIMITS.items():
        value = cells.get(name)
        if value is not None and len(value) > limit:
            return None, f"{name} is longer than {limit} characters"
        values[name] = value

    if not values["first_name"]:
        return None, "first_name is required"

    email = cells.get("email")
    if email is not None:
        email = email.lower()
        if len(email) > 255 or not EMAIL_PATTERN.match(email):
            return None, "email is not a valid address"
    values["email"] = email

    lead_status = cells.get("lead_status")
    if lead_status is not None:
        lead_status = lead_status.lower()
        if lead_status not in LeadStatusEnum.ALL:
            return None, f"lead_status must be one of {', '.join(LeadStatusEnum.ALL)}"
    values["lead_status"] = lead_status

    raw_tags = cells.get("tags") or ""
    tags = [t.strip() for t in raw_tags.split(";") if t.strip()]
    if len(tags) > MAX_TAGS or any(len(t) > MAX_TAG_LENGTH for t in tags):
        return None, f"tags allow at most {MAX_TAGS} tags of {MAX_TAG_LENGTH} characters"

    return ParsedRow(line=line, values=values, tags=tags), None


def parse_contact_csv(csv_text: str) -> ParseResult:
    """Parse and validate CSV text. Raises ImportFormatError when the file cannot be imported at all."""
    reader = csv.reader(io.StringIO(csv_text))
    try:
        header_row = next(reader)
    except StopIteration:
        raise ImportFormatError("The file is empty") from None
    headers = [_normalise_header(h) for h in header_row]

    unknown = [h for h in headers if h not in COLUMNS]
    if unknown:
        raise ImportFormatError(f"Unknown column(s): {', '.join(sorted(set(unknown)))}")
    if len(headers) != len(set(headers)):
        raise ImportFormatError("Each column may appear only once")
    missing = [c for c in REQUIRED_COLUMNS if c not in headers]
    if missing:
        raise ImportFormatError(f"Missing required column(s): {', '.join(missing)}")

    rows: list[ParsedRow] = []
    invalid: list[tuple[int, str]] = []
    total = 0
    for line_number, record in enumerate(reader, start=2):
        if not any(cell.strip() for cell in record):
            continue
        total += 1
        if total > MAX_IMPORT_ROWS:
            raise ImportFormatError(f"A file may contain at most {MAX_IMPORT_ROWS} rows")
        cells = {name: _cell(record[i]) if i < len(record) else None for i, name in enumerate(headers)}
        parsed, problem = _validate_row(line_number, cells)
        if problem is not None:
            invalid.append((line_number, problem))
        else:
            rows.append(parsed)
    return ParseResult(rows=rows, invalid=invalid, total_rows=total)


def _safe_cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text.startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


def export_contacts_csv(contacts: Iterable) -> str:
    """Render contacts as CSV with formula-injection protection."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(EXPORT_COLUMNS)
    for contact in contacts:
        tags = ";".join(contact.tags or [])
        created = contact.created_at.isoformat() if contact.created_at else ""
        writer.writerow(
            [
                _safe_cell(contact.first_name),
                _safe_cell(contact.last_name),
                _safe_cell(contact.email),
                _safe_cell(contact.phone),
                _safe_cell(contact.job_title),
                _safe_cell(contact.lead_status),
                _safe_cell(tags),
                "true" if contact.is_active else "false",
                created,
            ]
        )
    return buffer.getvalue()
