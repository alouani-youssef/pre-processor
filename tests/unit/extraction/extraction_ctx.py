from datetime import UTC, datetime

from app.core.contracts import LanguageCode, ProcessingContext


def make_ctx(language: LanguageCode = "en") -> ProcessingContext:
    return ProcessingContext(
        language=language,
        reference_time=datetime(2026, 11, 30, 8, 0, tzinfo=UTC),
        timezone="Africa/Casablanca",
        locale="en_US" if language == "en" else "fr_FR",
    )
