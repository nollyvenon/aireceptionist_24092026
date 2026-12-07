"""Personal data is replaced with tokens before a prompt leaves the system, and restored afterwards.

A redactor is created for one copilot call. It replaces each personal value with a token such as
[PERSON_1] or [EMAIL_1]; the same value always gets the same token within that call. The model only
ever sees tokens. Once the reply is back, the tokens are swapped for the original values, so staff
read names and numbers in drafts. The token map stays in memory and is never logged or stored.

Detection has two sources:

* Known values: the subject's own names, email, phone and company, matched case-insensitively on
  word boundaries. These come from the record, so they are caught wherever they appear.
* Patterns: card numbers that pass the Luhn check, email addresses, US SSN format, and phone
  numbers with at least ten digits. Each pattern is a heuristic. Free-text names of third parties
  are not detected (see docs/phases/phase-6-ai-copilot.md).

Overlapping matches are resolved in one pass over the original text, so a token is never re-scanned.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

PERSON = "PERSON"
ORGANISATION = "ORGANISATION"
EMAIL = "EMAIL"
PHONE = "PHONE"
CARD = "CARD"
SSN = "SSN"

KIND_ORDER = {PERSON: 0, ORGANISATION: 0, EMAIL: 1, CARD: 2, SSN: 3, PHONE: 4}

MIN_PHONE_DIGITS = 10
MIN_CARD_DIGITS = 13
MAX_CARD_DIGITS = 19

_EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![\w-])")
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_SSN = re.compile(r"(?<![\d-])\d{3}-\d{2}-\d{4}(?![\d-])")
_PHONE = re.compile(r"(?<![\w+])\+?\(?\d[\d ().-]*\d(?![\w])")
_ISO_DATE_PREFIX = re.compile(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?!\d)")
_TOKEN = re.compile(r"\[(PERSON|ORGANISATION|EMAIL|PHONE|CARD|SSN)_(\d+)\]")


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    kind: str
    value: str


def luhn_valid(digits: str) -> bool:
    """True when the digit string passes the Luhn checksum used by payment card numbers."""
    total = 0
    parity = len(digits) % 2
    for index, char in enumerate(digits):
        value = int(char)
        if index % 2 == parity:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _digits(text: str) -> str:
    return "".join(char for char in text if char.isdigit())


class PiiRedactor:
    """Tokenizes personal data in text and restores the tokens in a reply."""

    def __init__(self, known_values: Iterable[tuple[str, str | None]] = ()) -> None:
        cleaned = []
        for kind, value in known_values:
            if value is None:
                continue
            stripped = value.strip()
            if len(stripped) >= 2:
                cleaned.append((kind, stripped))
        # Longer values first, so "Ada Lovelace" wins over "Ada" when both are known.
        self._known = sorted(cleaned, key=lambda item: len(item[1]), reverse=True)
        self._tokens: dict[tuple[str, str], str] = {}
        self._originals: dict[str, str] = {}
        self._next_index: Counter[str] = Counter()
        self.counts: Counter[str] = Counter()

    def redact(self, text: str) -> str:
        """Return the text with every personal value replaced by its token."""
        spans = self._find_spans(text)
        pieces: list[str] = []
        cursor = 0
        for span in spans:
            pieces.append(text[cursor:span.start])
            pieces.append(self._token_for(span.kind, span.value))
            cursor = span.end
            self.counts[span.kind] += 1
        pieces.append(text[cursor:])
        return "".join(pieces)

    def restore(self, text: str) -> str:
        """Swap tokens in a model reply for the original values. Unknown tokens are left as they are."""
        return _TOKEN.sub(lambda match: self._originals.get(match.group(0), match.group(0)), text)

    def restore_payload(self, value):
        """Restore tokens in every string of a JSON-like structure."""
        if isinstance(value, str):
            return self.restore(value)
        if isinstance(value, list):
            return [self.restore_payload(item) for item in value]
        if isinstance(value, dict):
            return {key: self.restore_payload(item) for key, item in value.items()}
        return value

    def _find_spans(self, text: str) -> list[_Span]:
        candidates: list[_Span] = []
        for kind, value in self._known:
            pattern = re.compile(r"(?<!\w)" + re.escape(value) + r"(?!\w)", re.IGNORECASE)
            candidates.extend(_Span(m.start(), m.end(), kind, m.group(0)) for m in pattern.finditer(text))
        for m in _EMAIL.finditer(text):
            candidates.append(_Span(m.start(), m.end(), EMAIL, m.group(0)))
        for m in _CARD.finditer(text):
            digits = _digits(m.group(0))
            if MIN_CARD_DIGITS <= len(digits) <= MAX_CARD_DIGITS and luhn_valid(digits):
                candidates.append(_Span(m.start(), m.end(), CARD, m.group(0)))
        for m in _SSN.finditer(text):
            candidates.append(_Span(m.start(), m.end(), SSN, m.group(0)))
        for m in _PHONE.finditer(text):
            # A date with a time ("2026-11-01 09:00") has ten or more digits but is not a phone number.
            if len(_digits(m.group(0))) >= MIN_PHONE_DIGITS and not _ISO_DATE_PREFIX.match(m.group(0)):
                candidates.append(_Span(m.start(), m.end(), PHONE, m.group(0)))

        # Earliest start first, then longest, then the more specific kind. Kept spans never overlap.
        candidates.sort(key=lambda span: (span.start, -(span.end - span.start), KIND_ORDER[span.kind]))
        kept: list[_Span] = []
        last_end = -1
        for span in candidates:
            if span.start >= last_end:
                kept.append(span)
                last_end = span.end
        return kept

    def _token_for(self, kind: str, value: str) -> str:
        key = (kind, _digits(value) if kind == PHONE else value.lower())
        token = self._tokens.get(key)
        if token is None:
            self._next_index[kind] += 1
            token = f"[{kind}_{self._next_index[kind]}]"
            self._tokens[key] = token
            self._originals[token] = value
        return token
