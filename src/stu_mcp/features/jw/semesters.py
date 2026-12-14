"""Compare known JW term labels without changing source fields or record IDs."""
from __future__ import annotations

import re


def _key(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = re.sub(r"\s+", "", value)
    code = re.fullmatch(r"(20\d{2})-(20\d{2})-([123])", text)
    if code and int(code[2]) == int(code[1]) + 1:
        return text
    label = re.fullmatch(r"(20\d{2})年(春|秋)季学期", text)
    if label:
        year = int(label[1])
        start, term = (year - 1, 2) if label[2] == "春" else (year, 1)
        return f"{start}-{start + 1}-{term}"
    return None


def semester_matches(actual: object, requested: str) -> bool:
    """Accept exact labels or known spring/autumn aliases; never infer summer."""
    if actual == requested:
        return True
    known = _key(actual)
    return known is not None and known == _key(requested)
