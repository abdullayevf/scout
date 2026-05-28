import hashlib
import re

_DIGITS_ONLY = re.compile(r"\D+")


def normalize_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = _DIGITS_ONLY.sub("", raw)
    if not digits:
        return None
    # Common UZ prefixes:
    if digits.startswith("998"):
        pass
    elif digits.startswith("8") and len(digits) == 10:
        digits = "998" + digits[1:]
    elif len(digits) == 9:
        digits = "998" + digits
    if len(digits) != 12 or not digits.startswith("998"):
        return None
    return digits


def hash_phone(normalized: str) -> str:
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


# Candidate phone-like token: optional + then 9-16 chars of digits and the
# usual separators. normalize_phone() decides which candidates are real UZ
# numbers, so the regex can stay loose.
_CANDIDATE_RE = re.compile(r"\+?\d[\d\s\-().]{7,15}\d")


def extract_phones(*texts: str | None) -> list[str]:
    """Pull every valid UZ phone (normalized to 998XXXXXXXXX) out of free text.

    Scans each text for phone-like tokens and keeps the ones normalize_phone()
    accepts. Order-preserving, de-duplicated across all inputs. Used as a
    fallback when the OLX "show phone" reveal fails — descriptions usually
    carry one or more numbers.
    """
    out: list[str] = []
    seen: set[str] = set()
    for text in texts:
        if not text:
            continue
        for m in _CANDIDATE_RE.finditer(text):
            norm = normalize_phone(m.group(0))
            if norm and norm not in seen:
                seen.add(norm)
                out.append(norm)
    return out


def format_phone(normalized: str) -> str:
    """998901234567 -> +998 90 123 45 67. Passes non-12-digit input through."""
    d = _DIGITS_ONLY.sub("", normalized or "")
    if len(d) != 12 or not d.startswith("998"):
        return normalized
    return f"+{d[:3]} {d[3:5]} {d[5:8]} {d[8:10]} {d[10:12]}"
