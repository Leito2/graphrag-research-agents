"""Light local redactor (REQ-21; Presidio comes after the MVP): personal data and secrets out of excerpts.

It targets what study notes actually leak: e-mail addresses, phone numbers, secrets in URLs and API keys. The
patterns ask for strong shapes (separators, known key prefixes), so versions, dates, ports and IPs stay.
"""
import re

_RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("url_secret", re.compile(r"(?i)([?&](?:token|access_token|api_key|apikey|key|sig|signature|secret|"
                              r"password|auth|code)=)[^&\s#]+"), r"\1[REDACTED]"),
    ("secret", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|"
                          r"AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[A-Za-z0-9-]{10,}|"
                          r"hf_[A-Za-z0-9]{30,}|gw_[A-Za-z0-9-]+_[A-Za-z0-9]{20,})"), "[SECRET]"),
    ("secret", re.compile(r"(?i)\b((?:api[_-]?key|secret|password|passwd|token)\s*[:=]\s*['\"]?)"
                          r"(?!\[)[^\s'\"&]{8,}"), r"\1[SECRET]"),     # (?!\[): already redacted above
    ("email", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"), "[EMAIL]"),
    ("phone", re.compile(r"(?<![\w.+-])(?:\+\d{1,3}[\s-]?)?(?:\(?\d{2,4}\)?[\s-])?"
                         r"\d{3,4}[\s-]\d{4}(?![\w-])"), "[PHONE]"),
]


def redact(text: str) -> tuple[str, dict[str, int]]:
    """The text with personal data replaced, and how many replacements of each kind were made."""
    counts: dict[str, int] = {}
    for kind, pattern, replacement in _RULES:
        text, n = pattern.subn(replacement, text)
        if n:
            counts[kind] = counts.get(kind, 0) + n
    return text, counts
