"""Global output sanitizer for Yuzu chatbot responses."""

from __future__ import annotations

import re

# Thai Unicode block: U+0E00..U+0E7F
_THAI_CHAR = r"[\u0E00-\u0E7F]"

# Stray em-dash, en-dash, or hyphen inserted directly between two Thai characters
# (use [ \t]* instead of \s* so newlines before "- bullet" lists are preserved)
_STRAY_DASH_BETWEEN_THAI = re.compile(rf"(?<={_THAI_CHAR})[ \t]*[—–\-][ \t]*(?={_THAI_CHAR})")

# Raw Markdown heading prefix at start of a line (e.g., "## Title")
_MARKDOWN_HEADING_RE = re.compile(r"^[ \t]*#{1,6}[ \t]+", flags=re.MULTILINE)

# Three or more consecutive newlines
_EXCESS_NEWLINES_RE = re.compile(r"\n{3,}")


def clean_yuzu_response(text: str) -> str:
    """Normalize any chatbot reply into clean, readable plain text.

    - Removes raw Markdown bold/underline/heading markers (``**``, ``__``, ``# ``).
    - Removes stray em-dashes (``—``), en-dashes (``–``), hyphens between Thai
      characters, and Unicode replacement characters (``\\ufffd``).
    - Collapses 3+ consecutive newlines to a double newline and trims whitespace
      while preserving intentional single/double line breaks and ``-`` bullets.
    """
    if not text:
        return ""

    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = cleaned.replace("\ufffd", "")

    # Strip raw Markdown emphasis and line-leading heading markers
    cleaned = cleaned.replace("**", "").replace("__", "")
    cleaned = _MARKDOWN_HEADING_RE.sub("", cleaned)

    # Remove stray dashes injected inside/between Thai words
    cleaned = _STRAY_DASH_BETWEEN_THAI.sub("", cleaned)

    # Trim trailing spaces on each line, preserve leading bullets and newlines
    cleaned = "\n".join(line.rstrip() for line in cleaned.split("\n"))
    cleaned = _EXCESS_NEWLINES_RE.sub("\n\n", cleaned)
    return cleaned.strip()
