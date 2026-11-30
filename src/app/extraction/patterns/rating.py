"""Explicit ratings ("4/5", "5 stars", "10 sur 10") normalized to {value, scale}."""

import re

from app.core.contracts import Entity, ProcessingContext

from ._base import make_entity

_NUM = r"(\d+(?:[.,]\d+)?)"
_STARS = r"(?:stars?|étoiles?)"
_RATING = re.compile(
    rf"(?<![\w/.,]){_NUM}\s*{_STARS}\s+(?:out\s+of|sur)\s+(\d+)\b"
    rf"|(?<![\w/.,]){_NUM}\s*(?:/\s*(\d+)(?!\s*/\s*\d)(?![\d.,]\d)|\s+(?:out\s+of|sur)\s+(\d+))"
    rf"(?:\s+{_STARS}\b)?"
    rf"|(?<![\w/.,]){_NUM}\s*{_STARS}\b",
    re.IGNORECASE,
)
_DEFAULT_STAR_SCALE = 5
# Explicit N/M forms only count on rating scales; this rejects dates (15/12), 24/7, 1/2, 50/50.
_SCALES = {5, 10, 20, 100}
_NOT_A_RATING_AFTER = re.compile(
    r"\s*(?:hours?|h\b|heures?|pm\b|am\b|people|persons?|personnes?|guests?|couverts?)",
    re.IGNORECASE,
)


def _number(raw: str) -> int | float:
    value = float(raw.replace(",", "."))
    return int(value) if value.is_integer() else value


class RatingExtractor:
    name = "pattern.rating"

    def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]:
        out: list[Entity] = []
        for m in _RATING.finditer(text):
            if m.group(1) is not None:  # "3 étoiles sur 5"
                value, scale = m.group(1), m.group(2)
            elif m.group(3) is not None:  # "4/5", "10 out of 10", optionally "... stars"
                value, scale = m.group(3), m.group(4) or m.group(5)
            else:  # "5 stars"
                value, scale = m.group(6), str(_DEFAULT_STAR_SCALE)
            number, scale_n = _number(value), int(scale)
            if m.group(6) is None and (
                scale_n not in _SCALES
                or number > scale_n
                or _NOT_A_RATING_AFTER.match(text, m.end())
            ):
                continue
            rating = {"value": number, "scale": scale_n}
            out.append(make_entity(self.name, "rating", text, m.start(), m.end(), rating))
        return out
