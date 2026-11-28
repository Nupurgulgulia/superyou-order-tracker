"""Redaction of remark text before it reaches any tagger.

Strips: known organisation names (buyers, buyer DCs, warehouses,
transporters, SuperYou itself), emails, Indian phone numbers, vehicle
registration numbers, long numeric IDs, and person names that follow a title
or a role word (Mr, Smt, driver, contact...).

LIMITATION: regex redaction is not perfect. It will miss names written
without a title or role word, unusual phone formats and misspelt company
names. Treat it as a safety layer, not a guarantee, and review the LLM
dry-run payload before enabling any external call.
"""
from __future__ import annotations

import re

ALWAYS_ORGS = ("SuperYou", "Super You")

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
# +91 / 0 prefixes, 10-digit mobiles starting 6-9 (with optional spaces or
# dashes), and landlines like 022-2345 6789.
PHONE = re.compile(r"(?<!\w)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\w)|(?<!\w)0\d{2,4}[\s-]\d{3,4}[\s-]?\d{4}(?!\w)")
# MH 12 AB 1234, MH12AB1234, DL-1C-AB-1234, and Bharat series 22 BH 1234 AB.
VEHICLE = re.compile(r"\b[A-Z]{2}[\s-]?\d{1,2}[A-Z]?[\s-]?[A-Z]{1,3}[\s-]?\d{4}\b|\b\d{2}[\s-]?BH[\s-]?\d{4}[\s-]?[A-Z]{1,2}\b", re.I)
LONG_ID = re.compile(r"\b\d{6,}\b")
TITLE_NAME = re.compile(
    r"\b(?i:(Mr|Mrs|Ms|Miss|Dr|Shri|Smt|Sri|Kumari))\.?\s+[A-Z][a-z]+(\s+[A-Z][a-z]+)?"
    r"|\b(?i:(driver|contact|supervisor|picker|manager|spoke to|called|per|bhaiya))\s*[:\-]?\s+[A-Z][a-z]+(\s+[A-Z][a-z]+)?",
)


def redact(text: str | None, org_names: list[str] | tuple[str, ...] = ()) -> str:
    if not text:
        return ""
    out = text
    names = sorted({n for n in (*org_names, *ALWAYS_ORGS) if n and len(n.strip()) >= 3}, key=len, reverse=True)
    for n in names:
        out = re.sub(re.escape(n.strip()), "[ORG]", out, flags=re.I)
    out = EMAIL.sub("[EMAIL]", out)
    out = VEHICLE.sub("[VEHICLE]", out)
    out = PHONE.sub("[PHONE]", out)
    out = LONG_ID.sub("[ID]", out)

    def _person(m: re.Match) -> str:
        role = m.group(3)
        return f"{role} [PERSON]" if role else "[PERSON]"

    out = TITLE_NAME.sub(_person, out)
    return out
