"""The 1–5 feedback rating. An explicit rating in the text wins (Phase 1.5 design); the
text classifier is only the fallback for messages that state no number."""

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from app.core.contracts import LanguageCode, ProcessingContext
from app.extraction.patterns import RatingExtractor

_EXTRACTOR = RatingExtractor()


def to_five(value: float, scale: int) -> str:
    """`round_half_up(value * 5 / scale)`, clamped to 1–5 (the rule used to label the data)."""
    five = (Decimal(str(value)) * 5 / Decimal(scale)).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return str(min(5, max(1, int(five))))


def explicit_rating(text: str, language: LanguageCode) -> str | None:
    """The 1–5 value of the first written rating ("4/5", "5 étoiles", "9/10"), if any."""
    ctx = ProcessingContext(
        language=language,
        reference_time=datetime(2000, 1, 1, tzinfo=UTC),  # ratings never depend on time
        timezone="UTC",
        locale=language,
    )
    found = _EXTRACTOR.extract(text, ctx)
    if not found:
        return None
    value = found[0].value
    return to_five(value["value"], value["scale"])
