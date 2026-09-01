"""Turn a matched string into a typed value."""

import re

from ..errors import DockitError

TYPES = ("string", "int", "money", "date", "table")
_CURRENCY = re.compile(r"[^\d.,\-]+")


def _amount(raw: str) -> float:
    cleaned = _CURRENCY.sub("", raw).strip()
    if not cleaned:
        raise DockitError("BAD_INPUT", f"no number in {raw!r}")
    has_dot, has_comma = "." in cleaned, "," in cleaned
    if has_dot and has_comma:
        last_dot, last_comma = cleaned.rfind("."), cleaned.rfind(",")
        if last_dot > last_comma:
            cleaned = cleaned.replace(",", "")
        else:
            cleaned = cleaned.replace(".", "").replace(",", ".")
    elif has_dot and cleaned.count(".") > 1:
        # Multiple dots and no comma: the dots are thousands separators
        # (e.g. Indonesian "Rp 1.250.000"), not a decimal point.
        cleaned = cleaned.replace(".", "")
    elif has_comma and cleaned.count(",") > 1:
        cleaned = cleaned.replace(",", "")
    elif has_comma:
        cleaned = cleaned.replace(",", ".")
    return float(cleaned)


def to_type(raw, type_name: str):
    if type_name not in TYPES:
        raise DockitError("BAD_INPUT", f"unknown field type: {type_name}",
                          hint=f"use one of {', '.join(TYPES)}")
    if type_name == "table":
        return raw
    text = raw if isinstance(raw, str) else str(raw)
    if type_name == "string":
        return text.strip()
    if type_name == "int":
        digits = re.sub(r"[^\d\-]", "", text)
        if not digits:
            raise DockitError("BAD_INPUT", f"no integer in {text!r}")
        return int(digits)
    if type_name == "money":
        symbol = _CURRENCY.sub("", "") or None
        match = re.search(r"(Rp|IDR|USD|EUR|GBP|[$€£])", text)
        return {"amount": _amount(text),
                "currency": match.group(1) if match else symbol,
                "raw": text.strip()}
    stripped = text.strip()
    # dateutil's dayfirst/yearfirst hints only disambiguate all-numeric,
    # separator-delimited dates (12/04/2026 vs 04/12/2026); they do not
    # combine safely with an already-unambiguous ISO "YYYY-MM-DD" string
    # (dayfirst=True there can swap the month and day). Recognise ISO
    # directly rather than routing it through the heuristic parser.
    iso_match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", stripped)
    if iso_match:
        from datetime import date

        try:
            return date(*map(int, iso_match.groups())).isoformat()
        except ValueError as exc:
            raise DockitError("BAD_INPUT", f"unparseable date {text!r}: {exc}",
                              hint="add a stricter regex to the strategy")

    from dateutil import parser as date_parser

    try:
        parsed = date_parser.parse(stripped, dayfirst=True, fuzzy=True)
    except Exception as exc:
        raise DockitError("BAD_INPUT", f"unparseable date {text!r}: {exc}",
                          hint="add a stricter regex to the strategy")
    return parsed.date().isoformat()
