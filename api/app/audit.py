"""Logging helpers: guest-name masking and request ids."""

import re
import uuid


def new_request_id() -> str:
    return str(uuid.uuid4())


def mask_name(name: str) -> str:
    """'Priya Okafor' -> 'P**** O*****'."""
    return " ".join(p[0] + "*" * (len(p) - 1) if p else p for p in name.split(" "))


def mask_text(text: str, names: list[str]) -> str:
    """Replace each known guest name in free text with its masked form."""
    for n in sorted(names, key=len, reverse=True):
        text = re.sub(re.escape(n), mask_name(n), text, flags=re.IGNORECASE)
    return text
