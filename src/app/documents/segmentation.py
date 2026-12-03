"""Split a long document into line segments: headings, bullets and paragraphs.

Every segment is an exact slice of the text (`text[start:end] == segment.text`), trimmed of
surrounding whitespace, and remembers the most recent heading above it.
"""

import re
import unicodedata
from typing import Literal

from app.core.contracts._base import FrozenModel

SegmentKind = Literal["heading", "bullet", "paragraph"]

_BULLET = re.compile(r"\s*(?:[*\-•·▪–]|\d{1,2}[.)]|(?P<symbol>\S)\ufe0f?)\s+")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
MAX_HEADING_WORDS = 8


class Segment(FrozenModel):
    start: int
    end: int
    text: str
    kind: SegmentKind
    heading: str | None


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _title_case(line: str) -> bool:
    """Every word longer than 3 letters starts with a capital ("Who We Are", "Requirements")."""
    words = re.findall(r"[^\W\d_][\w'’]*", line)
    long_words = [w for w in words if len(w) > 3] or words
    return bool(long_words) and all(w[0].isupper() for w in long_words)


def _is_heading(line: str) -> bool:
    """Short, unpunctuated, and marked as a heading: a trailing `:`/`?`, or title case.

    Sentence-case lines without a marker ("Experience with GraphQL is a plus") are content.
    """
    if len(line.split()) > MAX_HEADING_WORDS or line.endswith((".", ";", ",")):
        return False
    return line.rstrip().endswith((":", "?", "?:")) or _title_case(line)


def _bullet_end(text: str, start: int, end: int) -> int | None:
    """End of a leading bullet marker (`*`, `-`, `1.`, or a symbol such as an emoji)."""
    m = _BULLET.match(text, start, end)
    if m is None or m.end() >= end:
        return None
    symbol = m.group("symbol")
    if symbol is not None and unicodedata.category(symbol) != "So":
        return None
    return m.end()


def _sentences(text: str, start: int, end: int) -> list[tuple[int, int]]:
    spans, cursor = [], start
    for m in _SENTENCE_BREAK.finditer(text, start, end):
        spans.append(_trim(text, cursor, m.start()))
        cursor = m.end()
    spans.append(_trim(text, cursor, end))
    return [(s, e) for s, e in spans if s < e]


def segment(text: str, max_chars: int = 400) -> list[Segment]:
    out: list[Segment] = []
    heading: str | None = None
    next_line = 0
    for line in text.split("\n"):
        line_start, next_line = next_line, next_line + len(line) + 1
        start, end = _trim(text, line_start, line_start + len(line))
        if start == end:
            continue
        bullet = _bullet_end(text, line_start, end)
        if bullet is not None:
            out.append(
                Segment(
                    start=bullet,
                    end=end,
                    text=text[bullet:end],
                    kind="bullet",
                    heading=heading,
                )
            )
            continue
        body = text[start:end]
        if _is_heading(body):
            heading = body.rstrip(":").strip()
            out.append(Segment(start=start, end=end, text=body, kind="heading", heading=heading))
            continue
        pieces = _sentences(text, start, end) if end - start > max_chars else [(start, end)]
        for s, e in pieces:
            out.append(Segment(start=s, end=e, text=text[s:e], kind="paragraph", heading=heading))
    return out
