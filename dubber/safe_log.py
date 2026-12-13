"""Safe logging.

In a public repository every log line is public. So nothing sensitive may be
printed: no keys, tokens, cookies, links, titles, scripts or raw error text.
Use `log()` for messages and `describe()` for exceptions, never print() directly.
"""
import os
import re

_NAME = re.compile(r"(KEY|TOKEN|SECRET|COOKIE|PASSWORD|REFRESH|JOB_SOURCE_URL)", re.I)
_URL = re.compile(r"https?://\S+")
_AUTH = re.compile(
    r"(?i)\b(bearer|access_token|refresh_token|api[_-]?key|client_secret)\b[\s=:\"']+[A-Za-z0-9._~+/\-]{8,}"
)
_extra = set()

_HINTS = [
    ("not a bot", "bot-check"),
    ("sign in", "bot-check"),
    ("private video", "private-or-unavailable"),
    ("unavailable", "private-or-unavailable"),
    ("uploadlimitexceeded", "channel-upload-limit"),
    ("quotaexceeded", "quota"),
    ("quota", "quota"),
    ("429", "rate-limit"),
    ("too many requests", "rate-limit"),
    ("401", "auth"),
    ("invalid_grant", "auth"),
    ("403", "forbidden"),
    ("no such file", "missing-file"),
    ("timed out", "network"),
    ("connection", "network"),
]


def _secret_values():
    vals = set(_extra)
    for key, value in os.environ.items():
        if value and _NAME.search(key):
            vals.add(value.strip())
            vals.update(part.strip() for part in value.splitlines())
    return {v for v in vals if len(v) >= 6}


def add_secret(value):
    """Register a value (for example a link given at run time) so it is always hidden."""
    if value and len(value) >= 6:
        _extra.add(value)
        if os.getenv("GITHUB_ACTIONS") == "true":
            print(f"::add-mask::{value}")


def redact(text):
    s = str(text)
    for value in sorted(_secret_values(), key=len, reverse=True):
        s = s.replace(value, "***")
    s = _URL.sub("[link]", s)
    return _AUTH.sub(lambda m: m.group(1) + "=***", s)


def log(message):
    print(redact(message)[:400], flush=True)


def error_hint(raw):
    """Turn raw tool output into a short category. The raw text is never printed."""
    low = str(raw).lower()
    for needle, label in _HINTS:
        if needle in low:
            return label
    return "unknown"


def describe(exc):
    return f"{type(exc).__name__}: {redact(exc)[:160]}"
