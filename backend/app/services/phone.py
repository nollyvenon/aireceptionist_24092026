"""Phone number normalisation for matching callers and contacts.

Numbers are compared in E.164 form ("+" followed by country code and subscriber
number, 8 to 15 digits). Input that cannot be normalised is rejected rather than guessed.
"""

import re
from typing import Optional

_NON_DIGITS = re.compile(r"\D")
_MIN_DIGITS = 8
_MAX_DIGITS = 15


def normalize_e164(raw: Optional[str]) -> Optional[str]:
    """Return the E.164 form of a phone number, or None when it is not a plausible number."""
    if not raw:
        return None
    value = raw.strip()
    if value.startswith("00"):
        value = "+" + value[2:]
    digits = _NON_DIGITS.sub("", value)
    if not (_MIN_DIGITS <= len(digits) <= _MAX_DIGITS):
        return None
    if value.startswith("+"):
        return "+" + digits
    # Without a leading "+" the country code is unknown, so the number is not E.164.
    return None


def lookup_variants(e164: str) -> list[str]:
    """Stored contact numbers may omit the plus sign or contain separators, so match several forms."""
    digits = e164.lstrip("+")
    return [e164, digits]
