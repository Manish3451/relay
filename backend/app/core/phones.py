"""Phone numbers in one form only: E.164 ("+15550142277"). Everything stored or dialled goes through here.

A caller who gives half a number ("my number is 555 0142") gets InvalidPhone, so the agent asks again instead of
saving a number nobody can call back.
"""

from __future__ import annotations

import phonenumbers


class InvalidPhone(ValueError):
    pass


def normalize_phone(raw: str, region: str = "US") -> str:
    """Loose input → E.164. Raises InvalidPhone if it is not a complete, possible number."""
    cleaned = (raw or "").strip()
    if not cleaned:
        raise InvalidPhone("empty phone number")
    try:
        parsed = phonenumbers.parse(cleaned, None if cleaned.startswith("+") else region)
    except phonenumbers.NumberParseException as exc:
        raise InvalidPhone(f"not a phone number: {raw!r}") from exc
    # "possible" (length rules), not "valid": the 555 test ranges used in demos are possible but not valid.
    # IS_POSSIBLE_LOCAL_ONLY (7 digits, no area code) is refused: nobody could dial it back.
    if phonenumbers.is_possible_number_with_reason(parsed) != phonenumbers.ValidationResult.IS_POSSIBLE:
        raise InvalidPhone(f"incomplete phone number: {raw!r}")
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def pretty_phone(e164: str) -> str:
    """+15550142277 → +1 555-014-2277 (for speech and the UI)."""
    try:
        return phonenumbers.format_number(phonenumbers.parse(e164, None), phonenumbers.PhoneNumberFormat.INTERNATIONAL)
    except phonenumbers.NumberParseException:
        return e164
