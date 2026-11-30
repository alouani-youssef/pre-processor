import json
from pathlib import Path
from typing import Any

from app.core.contracts import Entity
from app.extraction.duckling import interval_endpoints, to_entities

FIXTURES = json.loads((Path(__file__).parent / "fixtures/duckling_responses.json").read_text())


def mapped(case: str) -> list[Entity]:
    fixture = FIXTURES[case]
    out: list[Entity] = []
    for item in fixture["response"]:
        out.extend(to_entities(item, fixture["text"]))
    return out


def endpoints(case: str) -> list[tuple[str, str, object, str]]:
    fixture = FIXTURES[case]
    language = "fr" if fixture["locale"].startswith("fr") else "en"
    out = []
    for item in fixture["response"]:
        for e in interval_endpoints(item, fixture["text"], language):
            out.append((e.metadata["side"], e.type, e.value, fixture["text"][e.start : e.end]))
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


# --- intervals: review fixes (live fixtures, reftime 2026-11-30T08:00Z, Africa/Casablanca) ---


def test_open_to_end_is_not_shifted() -> None:
    assert [e.value for e in mapped("until_friday")] == [{"from": None, "to": "2026-12-04"}]
    assert mapped("before_7pm")[0].value == {"from": None, "to": "19:00"}


def test_overnight_range_keeps_from_day() -> None:
    entities = mapped("fr_23h_1h")
    assert [(e.type, e.value) for e in entities] == [
        ("time", {"from": "23:00", "to": "01:00"}),
        ("date", "2026-11-30"),
    ]


def test_multi_day_sub_day_grain_is_a_date_range() -> None:
    assert [(e.type, e.value) for e in mapped("by_friday")] == [
        ("date", {"from": "2026-11-30", "to": "2026-12-03"})
    ]
    assert [(e.type, e.value) for e in mapped("this_weekend")] == [
        ("date", {"from": "2026-12-04", "to": "2026-12-06"})
    ]


def test_endpoints_take_values_from_the_interval() -> None:
    assert endpoints("fr_23h_1h") == [
        ("from", "time", "23:00", "23h"),
        ("to", "time", "01:00", "1h"),
    ]
    assert endpoints("fr_730_9h") == [
        ("from", "time", "07:30", "7h30"),
        ("to", "time", "09:00", "9h"),
    ]


def test_endpoints_when_left_side_has_no_meridiem() -> None:
    assert endpoints("from_7_to_830pm") == [
        ("from", "time", "19:00", "7"),
        ("to", "time", "20:30", "8:30 PM"),
    ]


def test_date_interval_endpoints() -> None:
    assert endpoints("fr_1er_3_janvier") == [
        ("from", "date", "2027-01-01", "1er"),
        ("to", "date", "2027-01-03", "3 janvier"),
    ]


def test_open_interval_has_no_endpoints() -> None:
    assert endpoints("until_friday") == [] and endpoints("interval_open") == []


def test_duckling_meridiem_slip_is_flagged() -> None:
    (rng, _date) = mapped("between_7_and_9pm")
    assert rng.value == {"from": "07:00", "to": "21:00"}
    assert rng.metadata.get("ambiguous_meridiem") is True
    assert mapped("interval_minute")[0].metadata.get("ambiguous_meridiem") is None


def test_endpoint_split_prefers_the_interval_connector() -> None:
    """ "du 5 décembre à 19h au 6 décembre à 20h": split at "au", not at the first "à"."""
    text = "du 5 décembre à 19h au 6 décembre à 20h"
    item = {"body": text, "start": 0, "end": len(text), "dim": "time", "value": {
        "type": "interval",
        "from": {"grain": "hour", "value": "2026-12-05T19:00:00.000+01:00"},
        "to": {"grain": "hour", "value": "2026-12-06T21:00:00.000+01:00"},
    }}
    ends = interval_endpoints(item, text, "fr")
    assert [(e.metadata["side"], text[e.start : e.end]) for e in ends] == [
        ("from", "5 décembre à 19h"),
        ("to", "6 décembre à 20h"),
    ]
