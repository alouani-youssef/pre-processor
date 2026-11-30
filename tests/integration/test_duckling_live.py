"""Against the real Duckling container: `docker compose up -d duckling`."""

from collections.abc import Iterator
from datetime import UTC, datetime

import httpx
import pytest

from app.core.contracts import LanguageCode, ProcessingContext
from app.extraction.duckling import DucklingExtractor
from settings import get_settings

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def extractor() -> Iterator[DucklingExtractor]:
    with httpx.Client(timeout=5) as client:
        yield DucklingExtractor(client, get_settings().duckling_url)


def ctx(language: LanguageCode) -> ProcessingContext:
    return ProcessingContext(
        language=language,
        reference_time=datetime(2026, 11, 30, 8, 0, tzinfo=UTC),
        timezone="Africa/Casablanca",
        locale="en_US" if language == "en" else "fr_FR",
    )


def found(
    extractor: DucklingExtractor, text: str, language: LanguageCode
) -> set[tuple[str, object]]:
    return {(e.type, str(e.value)) for e in extractor.extract(text, ctx(language))}


def test_party_size_survives_en(extractor: DucklingExtractor) -> None:
    got = found(extractor, "Table for 4 tomorrow at 7 PM", "en")
    assert {("number", "4"), ("date", "2026-12-01"), ("time", "19:00")} <= got


def test_french_booking(extractor: DucklingExtractor) -> None:
    got = found(extractor, "Une table pour 4 demain à 18h30", "fr")
    assert {("number", "4"), ("date", "2026-12-01"), ("time", "18:30")} <= got


def test_modify_interval_endpoints_en(extractor: DucklingExtractor) -> None:
    text = "move it from 7 PM to 8:30 PM"
    ends = [e for e in extractor.extract(text, ctx("en")) if e.metadata.get("part") == "endpoint"]
    assert [(e.value, text[e.start : e.end]) for e in ends] == [
        ("19:00", "7 PM"),
        ("20:30", "8:30 PM"),
    ]


def test_modify_interval_endpoints_fr(extractor: DucklingExtractor) -> None:
    text = "passer de 19h à 20h30"
    ends = [e for e in extractor.extract(text, ctx("fr")) if e.metadata.get("part") == "endpoint"]
    assert [e.value for e in ends] == ["19:00", "20:30"]
