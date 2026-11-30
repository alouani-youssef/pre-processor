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


def endpoint_values(extractor: DucklingExtractor, text: str, language: LanguageCode) -> list[str]:
    entities = extractor.extract(text, ctx(language))
    return [str(e.value) for e in entities if e.metadata.get("part") == "endpoint"]


def test_review_interval_cases(extractor: DucklingExtractor) -> None:
    assert endpoint_values(extractor, "from 7 to 8:30 PM", "en") == ["19:00", "20:30"]
    assert endpoint_values(extractor, "de 23h à 1h", "fr") == ["23:00", "01:00"]
    assert ("date", "{'from': None, 'to': '2026-12-04'}") in found(extractor, "until Friday", "en")
    assert ("time", "{'from': None, 'to': '19:00'}") in found(extractor, "before 7pm", "en")
    weekend = found(extractor, "this weekend", "en")
    assert ("date", "{'from': '2026-12-04', 'to': '2026-12-06'}") in weekend


def test_dates_next_to_references_survive(extractor: DucklingExtractor) -> None:
    from app.extraction.aggregation import resolve
    from app.extraction.candidates import extract_candidates
    from app.extraction.patterns import ReferenceExtractor

    def kept(text: str) -> set[tuple[str, str]]:
        found = extract_candidates(text, ctx("en"), first=[ReferenceExtractor()], then=[extractor])
        return {(e.type, str(e.value)) for e in resolve(found).entities}

    got = kept("Please cancel reservation BK-2026-5544 for December 22nd.")
    assert {("reference", "BK-2026-5544"), ("date", "2026-12-22")} <= got
    moved = kept(
        "Could I push back my reservation time for ref BK-2026-4491 "
        "from 6:30 PM to 7:30 PM tonight?"
    )
    assert ("time", "{'from': '18:30', 'to': '19:30'}") in moved
    assert {("time", "18:30"), ("time", "19:30")} <= moved
