"""Sanitise untrusted text from AI model output (and user free text before it is
put into a prompt).

Model output is data, never instructions: the backend only ever reads it into
strict pydantic schemas, and nothing in it is executed, fetched or routed on —
the one exception is the Blender script, which goes through the static screen
and the sandboxed runner (:mod:`app.reconstruction.blender`). These helpers keep
the *text* fields harmless wherever they are displayed or exported (React DOM,
SVG, DXF, print):

- Unicode NFC; control, format (bidi overrides, zero-width), surrogate,
  private-use and unassigned code points removed; whitespace collapsed.
- Markup / template characters ``< > ` { }`` and backslashes removed.
- URLs, e-mail addresses and ``data:``/``javascript:`` schemes removed.
- Hard length caps (room names and labels: 40; notes and warnings: 300–500).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator

_DROP_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"}
_MARKUP = str.maketrans("", "", "<>`{}\\")
_URL = re.compile(
    r"(?i)\b(?:https?|ftp|file|data|javascript|vbscript)\s*:\S*|\bwww\.\S+|[\w.+-]{1,64}@[\w-]+\.[\w.-]+"
)


def clean_text(value: str, max_len: int) -> str:
    # Bound work before Unicode normalisation and e-mail matching on model output.
    text = unicodedata.normalize("NFC", value[: max_len * 2 + 256])
    text = "".join(" " if ch in "\t\n\r\v\f" else ch for ch in text)
    text = "".join(ch for ch in text if unicodedata.category(ch) not in _DROP_CATEGORIES)
    text = text.translate(_MARKUP)
    text = _URL.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_len].rstrip()


def _before(max_len: int):
    """Trim (instead of rejecting) overlong model text before length validation."""

    def run(v):
        return clean_text(v, max_len) if isinstance(v, str) else v

    return run


def _non_empty(v: str) -> str:
    if not v:
        raise ValueError("empty after sanitisation")
    return v


def SafeText(max_len: int):
    """Untrusted free text: sanitised and truncated to ``max_len`` (may become empty)."""
    return Annotated[str, BeforeValidator(_before(max_len))]


def SafeName(max_len: int = 40):
    """Untrusted label/name: sanitised, truncated, must stay non-empty."""
    return Annotated[str, BeforeValidator(_before(max_len)), AfterValidator(_non_empty)]
