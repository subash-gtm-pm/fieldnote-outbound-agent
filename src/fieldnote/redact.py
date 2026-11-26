"""Redact emails and secret query parameters before anything is logged or cached."""

import re

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SECRET_QUERY_RE = re.compile(
    r"([?&](?:key|api_key|access_token|token)=)[^&\s]+",
    re.IGNORECASE,
)


def redact_text(text: str) -> str:
    cleaned = EMAIL_RE.sub("[redacted-email]", text)
    return SECRET_QUERY_RE.sub(r"\1[redacted]", cleaned)


def safe_url(url: str) -> str:
    return SECRET_QUERY_RE.sub(r"\1[redacted]", url)
