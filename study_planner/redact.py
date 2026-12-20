"""Remove credential material from messages that might be printed or logged."""

from __future__ import annotations

import re

_BEARER = re.compile(r"(Bearer\s+)\S+", re.IGNORECASE)
_ACCESS_TOKEN = re.compile(r"(access_token=)[^&\s]+", re.IGNORECASE)
_YA29 = re.compile(r"ya29\.[0-9A-Za-z\-_]+")


def redact(text: str) -> str:
    cleaned = _BEARER.sub(r"\1[redacted]", text)
    cleaned = _ACCESS_TOKEN.sub(r"\1[redacted]", cleaned)
    cleaned = _YA29.sub("[redacted]", cleaned)
    return cleaned
