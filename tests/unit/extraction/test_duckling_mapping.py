import json
from pathlib import Path
from typing import Any

from app.core.contracts import Entity
from app.extraction.duckling import to_entities

FIXTURES = json.loads((Path(__file__).parent / "fixtures/duckling_responses.json").read_text())


def mapped(case: str) -> list[Entity]:
    fixture = FIXTURES[case]
    out: list[Entity] = []
    for item in fixture["response"]:
        out.extend(to_entities(item, fixture["text"]))
    return out


def summary(entities: list[Entity]) -> list[tuple[str, Any, str]]:
    return [(e.type, e.value, e.raw) for e in entities]


def test_integer_number() -> None:
    assert summary(mapped("number_int")) == [("number", 4, "4")]
    assert isinstance(mapped("number_int")[0].value, int)


def test_decimal_number() -> None:
    assert summary(mapped("number_float")) == [("number", 4.5, "4.5"), ("number", 5, "5")]


def test_minute_grain_gives_date_and_time() -> None:
    entities = mapped("time_minute")
    assert summary(entities) == [
        ("date", "2026-12-01", "tomorrow at 7:30 PM"),
        ("time", "19:30", "tomorrow at 7:30 PM"),
    ]
    assert {e.metadata["part"] for e in entities} == {"date", "time"}
    assert all(e.extractor == "duckling" for e in entities)


def test_day_grain_gives_date_only() -> None:
    assert summary(mapped("time_day")) == [("date", "2026-12-15", "on December 15th")]


def test_month_grain_keeps_grain() -> None:
    (entity,) = mapped("time_month")
    assert (entity.type, entity.value, entity.metadata["grain"]) == ("date", "2027-01-01", "month")


def test_minute_interval_is_inclusive_range() -> None:
    entities = mapped("interval_minute")
    assert summary(entities) == [
        ("time", {"from": "19:00", "to": "20:30"}, "from 7 PM to 8:30 PM"),
        ("date", "2026-11-30", "from 7 PM to 8:30 PM"),
    ]
    assert entities[0].metadata["part"] == "range"


def test_open_interval() -> None:
    entities = mapped("interval_open")
    assert entities[0].value == {"from": "20:00", "to": None}


def test_day_interval() -> None:
    assert summary(mapped("interval_days")) == [
        ("date", {"from": "2026-12-01", "to": "2026-12-03"}, "from December 1 to December 3")
    ]


def test_french_time() -> None:
    assert [e.value for e in mapped("fr_minute")] == ["2026-12-01", "18:30"]


def test_date_uses_local_time() -> None:
    item = {
        "body": "at 00:30",
        "start": 0,
        "end": 8,
        "dim": "time",
        "value": {"type": "value", "grain": "minute", "value": "2026-12-01T00:30:00.000+01:00"},
    }
    assert [e.value for e in to_entities(item, "at 00:30")] == ["2026-12-01", "00:30"]


def test_offsets_slice_original() -> None:
    text = "Café 🍷 pour 4"
    item = {
        "body": "4",
        "start": 12,
        "end": 13,
        "dim": "number",
        "value": {"type": "value", "value": 4},
    }
    (entity,) = to_entities(item, text)
    assert text[entity.start : entity.end] == "4" == entity.raw


def test_unknown_dimension_is_ignored() -> None:
    item = {"body": "5 km", "start": 0, "end": 4, "dim": "distance", "value": {"type": "value"}}
    assert to_entities(item, "5 km") == []


def test_month_interval_end_is_inclusive() -> None:
    item = {
        "body": "from January to March",
        "start": 0,
        "end": 21,
        "dim": "time",
        "value": {
            "type": "interval",
            "from": {"grain": "month", "value": "2027-01-01T00:00:00.000+01:00"},
            "to": {"grain": "month", "value": "2027-04-01T00:00:00.000+01:00"},
        },
    }
    (entity,) = to_entities(item, "from January to March")
    assert entity.value == {"from": "2027-01-01", "to": "2027-03-01"}
