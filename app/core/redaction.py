"""
app/core/redaction.py

Free-text PII redaction for Trial (Phase 1).

Used to scrub doctor-supplied free text BEFORE it leaves the backend:
  • chat input  -> redacted before dispatch to the LLM agent (BE-P1-05)
  • feedback comment -> redacted before it is stored in `trial_feedback` (BE-P1-04)

Design notes
------------
  • Pure functions, no I/O.  Operates on `str` only.
  • Two layers of rules, applied in order:
        1. STRUCTURED PII  — high-precision patterns (email, VN phone, CCCD/CMND,
           dates, patient code).  Low false-positive rate.
        2. CONTEXTUAL NAMES — a capitalised Vietnamese name is only redacted when
           it directly follows a trigger token ("BN", "bệnh nhân", "BS", "Dr.",
           an honorific, or a "tên/họ tên" label).  Bare capitalised words are
           left alone — Vietnamese capitalises sentence starts and many clinical
           terms (Lumbar, L4-L5), so blanket capitalised-token redaction would be
           far too noisy.
  • Every match is replaced by a stable placeholder token (`[EMAIL]`, `[SĐT]`,
    `[TÊN]`, ...).  `redact()` is idempotent — re-running over already-redacted
    text leaves the tokens intact.
  • This module deliberately exposes `contains_pii()` so the de-id detector
    (BE-P1-01) can reuse the exact same pattern set on image metadata / OCR text
    instead of duplicating regexes.
"""

from __future__ import annotations

import re

# ── Vietnamese letter classes ─────────────────────────────────────────────────
# Precomposed Vietnamese letters live in U+00C0–U+1EF9, interleaving upper/lower
# case, so a single range cannot express "uppercase only".  We enumerate them.
_VN_UPPER_ACCENTED = "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ"
_VN_LOWER_ACCENTED = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
_VN_UPPER = "A-Z" + _VN_UPPER_ACCENTED
_VN_LOWER = "a-z" + _VN_LOWER_ACCENTED

# A single capitalised name word: uppercase start, then any (cased) letters.
# `*` (not `+`) so a single-letter component like the "A" in "Nguyễn Văn A" counts.
_NAME_WORD = rf"[{_VN_UPPER}][{_VN_UPPER}{_VN_LOWER}]*"
# 1–4 capitalised words.
_NAME = rf"{_NAME_WORD}(?:\s+{_NAME_WORD}){{0,3}}"
# Separator allowed between a trigger and the name it labels.
_SEP = r"[\s:–\-]+"


def _name_rule(trigger: str) -> tuple[re.Pattern[str], str]:
    """Build a (pattern, replacement) that keeps the trigger but blanks the name."""
    pattern = re.compile(rf"\b({trigger}){_SEP}({_NAME})")
    return pattern, r"\g<1> [TÊN]"


# ── Rule registry (ordered) ───────────────────────────────────────────────────
# Structured rules run first; contextual-name rules last.  Order within the
# structured block matters: 12-digit CCCD must be consumed before phone rules so
# a national-ID number is not mis-tagged as a phone number.
REDACTION_RULES: list[tuple[re.Pattern[str], str]] = [
    # 1. Email
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
    # 2. Patient code mentioned with a value (must contain a digit) -> [MÃ CA]
    (re.compile(r"(?i)\bmã\s*(?:ca|bn|bệnh\s*nhân)\b[\s:\-]*[\w\-/]*\d[\w\-/]*"), "[MÃ CA]"),
    # 3. ISO date 1990-05-12
    (re.compile(r"(?<!\d)\d{4}-\d{1,2}-\d{1,2}(?!\d)"), "[NGÀY]"),
    # 4. Date dd/mm/yyyy (also . or - separators)
    (re.compile(r"(?<!\d)\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}(?!\d)"), "[NGÀY]"),
    # 5. CCCD — 12 digits
    (re.compile(r"(?<!\d)\d{12}(?!\d)"), "[CCCD]"),
    # 6. VN phone, international form (+84 / 84)
    (re.compile(r"(?<!\d)\+?84[\s.\-]?\d{2,3}[\s.\-]?\d{3,4}[\s.\-]?\d{3,4}(?!\d)"), "[SĐT]"),
    # 7. VN phone, domestic with separators (0xx xxx xxxx)
    (re.compile(r"(?<!\d)0\d{2,3}[\s.\-]\d{3}[\s.\-]\d{3,4}(?!\d)"), "[SĐT]"),
    # 8. VN phone, domestic plain (10 digits)
    (re.compile(r"(?<!\d)0\d{9}(?!\d)"), "[SĐT]"),
    # 9. CMND — 9 digits
    (re.compile(r"(?<!\d)\d{9}(?!\d)"), "[CMND]"),
    # 10. Bare patient-code-like token (e.g. BV2024-0001)
    (re.compile(r"\b[A-Z]{2,4}\d{3,}[\w\-]*\b"), "[MÃ CA]"),
    # 11–15. Contextual names after a trigger token.
    _name_rule(r"BN|Bn|bn"),
    _name_rule(r"BS|Bs|bs|[Bb]ác\s+s[ĩỹ]|[Bb]ệnh\s+nhân"),
    _name_rule(r"Dr\.?|DR\.?|Mr\.?|Mrs\.?|Ms\.?|[Pp]atient"),
    _name_rule(r"[Ôô]ng|[Bb]à|[Aa]nh|[Cc]hị|[Cc]ô|[Cc]hú"),
    _name_rule(r"[Hh]ọ(?:\s+và)?\s+tên|[Hh]ọ\s+tên|[Tt]ên"),
]


def redact(text: str) -> str:
    """
    Replace every PII span in `text` with a placeholder token.

    Idempotent: applying `redact` to already-redacted text returns it unchanged.
    Returns the input unchanged when it is empty/falsy.
    """
    if not text:
        return text
    for pattern, replacement in REDACTION_RULES:
        text = pattern.sub(replacement, text)
    return text


def contains_pii(text: str) -> bool:
    """
    Return True if any redaction rule matches `text`.

    Note: contextual-name rules require a trigger token, so a bare capitalised
    name with no trigger (e.g. residual EXIF "Nguyen Van A") returns False here —
    the de-id detector handles that case via identifying-metadata-tag checks.
    """
    if not text:
        return False
    return any(pattern.search(text) for pattern, _ in REDACTION_RULES)
