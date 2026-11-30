"""Run the extractors in two passes so Duckling never reads inside a pattern match.

Duckling reads the year in "BK-2026-5544 for December 22nd" as part of one long date;
the reference then wins the overlap and the real date is lost. So the pattern extractors
run first, their spans are blanked with spaces (same length, so offsets never move), and
the second pass (Duckling) reads the rest. Status words are not blanked: they are words,
not codes, and never swallow a date.
"""

from collections.abc import Sequence

from app.core.contracts import Entity, ProcessingContext
from app.core.interfaces import EntityExtractor

BLANKED_TYPES = frozenset({"reference", "email", "phone", "rating"})


def _blank(text: str, spans: Sequence[tuple[int, int]]) -> str:
    chars = list(text)
    for start, end in spans:
        chars[start:end] = " " * (end - start)
    return "".join(chars)


def extract_candidates(
    text: str,
    ctx: ProcessingContext,
    first: Sequence[EntityExtractor],
    then: Sequence[EntityExtractor],
) -> list[Entity]:
    found = [e for x in first for e in x.extract(text, ctx)]
    blanked = _blank(text, [(e.start, e.end) for e in found if e.type in BLANKED_TYPES])
    for x in then:
        for e in x.extract(blanked, ctx):
            found.append(e.model_copy(update={"raw": text[e.start : e.end]}))
    return found
