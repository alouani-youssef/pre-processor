"""Split a long document into line segments: headings, bullets and paragraphs.

Every segment is an exact slice of the text (`text[start:end] == segment.text`), trimmed of
surrounding whitespace, and remembers the most recent heading above it.
"""

import re
from typing import Literal

from app.core.contracts._base import FrozenModel

SegmentKind = Literal["heading", "bullet", "paragraph"]

_BULLET = re.compile(r"\s*(?:[*\-•·▪–]|\d{1,2}[.)])\s+")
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


def _is_heading(line: str) -> bool:
    return len(line.split()) <= MAX_HEADING_WORDS and not line.endswith((".", ";", ","))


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
        bullet = _BULLET.match(text, line_start, end)
        if bullet is not None and bullet.end() < end:
            out.append(
                Segment(
                    start=bullet.end(),
                    end=end,
                    text=text[bullet.end() : end],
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
