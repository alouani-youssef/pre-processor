import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.datasets.validation import Issue, validate, validate_split
from app.use_cases.loader import load_use_case

ROOT = Path(__file__).resolve().parents[3]
USE_CASE = load_use_case(ROOT / "uses_cases/reservation_management/def.yaml")

BASE: dict[str, Any] = {
    "dataset": {
        "name": "t",
        "version": "1.0",
        "language": "en",
        "entity_schema": {"name": "reservation_management", "version": 4},
        "reference_date": "2026-11-30",
        "reference_timezone": "Africa/Casablanca",
        "reference_time": "2026-11-30T08:00:00Z",
        "examples": [
            {
                "id": "A1",
                "intent": "reservation.create",
                "text": "Table for 4 on Friday",
                "entities": [
                    {"type": "party_size", "value": "4", "start": 10, "end": 11, "normalized": 4},
                    {
                        "type": "booking_date",
                        "value": "Friday",
                        "start": 15,
                        "end": 21,
                        "normalized": "2026-12-04",
                    },
                ],
            },
        ],
    }
}


def raw() -> dict[str, Any]:
    return copy.deepcopy(BASE)


def ex(data: dict[str, Any], i: int = 0) -> dict[str, Any]:
    example: dict[str, Any] = data["dataset"]["examples"][i]
    return example


def codes(issues: list[Issue]) -> list[tuple[str, str]]:
    return [(i.code, i.severity) for i in issues]


def test_clean_dataset_has_no_issues() -> None:
    assert validate(raw(), USE_CASE) == []


@pytest.mark.parametrize("field", ["language", "reference_time", "reference_timezone"])
def test_header_fields_required(field: str) -> None:
    data = raw()
    del data["dataset"][field]
    assert ("header", "error") in codes(validate(data, USE_CASE))


def test_unsupported_language_and_wrong_schema() -> None:
    data = raw()
    data["dataset"]["language"] = "ar"
    data["dataset"]["entity_schema"] = {"name": "other", "version": 1}
    got = codes(validate(data, USE_CASE))
    assert got.count(("header", "error")) == 2 and ("schema_version", "warning") in got


def test_duplicate_id_and_text() -> None:
    data = raw()
    data["dataset"]["examples"].append(copy.deepcopy(ex(data)))
    got = codes(validate(data, USE_CASE))
    assert ("duplicate_id", "error") in got and ("duplicate_text", "warning") in got


def test_unknown_intent_and_type() -> None:
    data = raw()
    ex(data)["intent"] = "reservation.fly"
    ex(data)["entities"].append({"type": "colour", "value": "red"})
    got = codes(validate(data, USE_CASE))
    assert ("unknown_intent", "error") in got and ("undeclared_type", "error") in got


def test_none_intent_is_built_in() -> None:
    data = raw()
    ex(data)["intent"] = "none"
    got = codes(validate(data, USE_CASE))
    assert ("unknown_intent", "error") not in got and ("none_with_entities", "warning") in got


def test_entity_without_offsets() -> None:
    data = raw()
    ex(data)["entities"].append(
        {"type": "feedback_text", "value": "great", "annotation_kind": "label"}
    )
    assert ("missing_offsets", "error") in codes(validate(data, USE_CASE))


def test_label_with_offsets_and_bad_value() -> None:
    data = raw()
    ex(data)["entities"] += [
        {"type": "policy_topic", "value": "dress_code", "start": 0, "end": 5},
        {"type": "modification_field", "value": "colour"},
    ]
    got = codes(validate(data, USE_CASE))
    assert ("label_offsets", "error") in got and ("label_value", "error") in got


def test_span_mismatch_and_overlap() -> None:
    data = raw()
    ex(data)["entities"][0]["end"] = 12
    ex(data)["entities"].append({"type": "booking_time", "value": "4 on", "start": 10, "end": 14})
    got = codes(validate(data, USE_CASE))
    assert ("span_mismatch", "error") in got and ("overlap", "error") in got


@pytest.mark.parametrize(
    ("type_", "value", "normalized", "ok"),
    [
        ("party_size", "4", 4, True),
        ("party_size", "over 6", {"min": 7}, True),
        ("party_size", "over 6", ">6", False),
        ("party_size", "4", "4", False),
        ("booking_date", "Friday", "2026-12-04", True),
        ("booking_date", "Friday", "04/12/2026", False),
        ("booking_time", "7 PM", "19:00", True),
        ("booking_time", "7 to 9", {"from": "19:00", "to": "21:00"}, True),
        ("booking_time", "7 PM", "7pm", False),
        ("stated_rating", "4/5", {"value": 4, "scale": 5}, True),
        ("stated_rating", "4/5", 4, False),
        ("reservation_status", "confirmed", "confirmed", True),
        ("reservation_status", "confirmed", "ok", False),
        ("email", "A@B.co", "a@b.co", True),
        ("email", "A@B.co", "A@B.co", False),
        ("booking_reference", "ref-1", "REF-1", True),
        ("phone", "0612345678", "+212612345678", True),
        ("phone", "0612345678", "0612345678", False),
    ],
)
def test_normalized_formats(type_: str, value: str, normalized: Any, ok: bool) -> None:
    data = raw()
    text = f"x {value} y"
    ex(data).update(
        {
            "text": text,
            "entities": [
                {
                    "type": type_,
                    "value": value,
                    "start": 2,
                    "end": 2 + len(value),
                    "normalized": normalized,
                }
            ],
        }
    )
    assert (("normalized", "error") not in codes(validate(data, USE_CASE))) is ok


def test_text_entity_with_normalized_is_a_warning() -> None:
    data = raw()
    ex(data).update(
        {
            "text": "x near the window",
            "entities": [
                {
                    "type": "special_request",
                    "value": "near the window",
                    "start": 2,
                    "end": 17,
                    "normalized": "window",
                }
            ],
        }
    )
    assert codes(validate(data, USE_CASE)) == [("normalized", "warning")]


def test_role_slots_accept_any_known_format() -> None:
    data = raw()
    ex(data).update(
        {
            "text": "from 2 to 3",
            "entities": [
                {"type": "previous_value", "value": "2", "start": 5, "end": 6, "normalized": 2},
                {"type": "new_value", "value": "3", "start": 10, "end": 11, "normalized": 3},
            ],
        }
    )
    assert validate(data, USE_CASE) == []


def test_train_eval_overlap() -> None:
    train, eval_ = raw(), raw()
    ex(eval_)["id"] = "E1"
    (issue,) = validate_split(train, eval_)
    assert (issue.code, issue.severity, issue.example_id) == ("train_eval_overlap", "error", "E1")


def test_real_datasets_are_clean() -> None:
    for lang in ("en", "fr"):
        files = {
            s: yaml.safe_load(
                (ROOT / f"uses_cases/reservation_management/{lang}/reservation_management_{s}.yaml").read_text()
            )
            for s in ("train", "eval")
        }
        for split, data in files.items():
            errors = [i for i in validate(data, USE_CASE) if i.severity == "error"]
            assert errors == [], (lang, split, errors[:5])
        assert validate_split(files["train"], files["eval"]) == []


# --- review fixes: never crash on malformed input; strict offsets and formats ---


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {"dataset": []},
        {"dataset": {"examples": {"a": 1}}},
        {"dataset": {"examples": ["text"]}},
        {"dataset": {"entity_schema": "reservation_management", "examples": []}},
    ],
)
def test_malformed_structure_is_reported_not_raised(bad: Any) -> None:
    issues = validate(bad, USE_CASE)
    assert issues and all(i.severity == "error" for i in issues if i.code == "structure")
    assert any(i.code in ("structure", "header") for i in issues)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda e: e.update(entities={"a": 1}),
        lambda e: e.update(entities=["x"]),
        lambda e: e.update(id=["A"]),
        lambda e: e["entities"][0].update(type=["x"]),
        lambda e: e.update(text=None),
        lambda e: e.update(intent=None),
        lambda e: e.pop("id"),
        lambda e: e["entities"][0].update(value=4),
    ],
)
def test_malformed_examples_are_reported_not_raised(mutate: Any) -> None:
    data = raw()
    mutate(ex(data))
    assert any(i.severity == "error" for i in validate(data, USE_CASE))


@pytest.mark.parametrize(
    ("start", "end"),
    [(-2, 21), (100, 200), (10, 5), (10, 10), ("10", 11), (10.0, 11), (False, True)],
)
def test_offsets_must_be_in_range(start: Any, end: Any) -> None:
    data = raw()
    ex(data)["entities"][0].update(start=start, end=end)
    assert ("bad_offsets", "error") in codes(validate(data, USE_CASE))


@pytest.mark.parametrize("version", [None, 1.5, ""])
def test_header_version_must_be_a_string(version: Any) -> None:
    data = raw()
    if version is None:
        del data["dataset"]["version"]
    else:
        data["dataset"]["version"] = version
    assert ("header", "error") in codes(validate(data, USE_CASE))


@pytest.mark.parametrize(
    ("type_", "value", "normalized"),
    [
        ("stated_rating", "4/5", {"value": 4, "scale": 0}),
        ("stated_rating", "4/5", {"value": True, "scale": 5}),
        ("stated_rating", "9/5", {"value": 9, "scale": 5}),
        ("booking_date", "Friday", "2026-13-45"),
        ("booking_date", "Friday", {"from": "2026-12-20", "to": "2026-12-15"}),
    ],
)
def test_stricter_formats(type_: str, value: str, normalized: Any) -> None:
    data = raw()
    ex(data).update({"text": f"x {value} y", "entities": [
        {"type": type_, "value": value, "start": 2, "end": 2 + len(value), "normalized": normalized}
    ]})
    assert ("normalized", "error") in codes(validate(data, USE_CASE))


def test_role_normalized_must_fit_an_accepted_type() -> None:
    data = raw()
    ex(data).update({"text": "from 7 PM to banana", "entities": [
        {"type": "new_value", "value": "banana", "start": 13, "end": 19, "normalized": "banana"},
    ]})
    assert ("normalized", "error") in codes(validate(data, USE_CASE))


def test_role_normalized_follows_modification_field() -> None:
    data = raw()
    ex(data).update({"text": "move to 9 PM", "intent": "reservation.modify", "entities": [
        {"type": "new_value", "value": "9 PM", "start": 8, "end": 12, "normalized": 21},
        {"type": "modification_field", "value": "booking_time"},
    ]})
    assert ("normalized", "error") in codes(validate(data, USE_CASE))
    ex(data)["entities"][0]["normalized"] = "21:00"
    assert validate(data, USE_CASE) == []


def test_split_check_survives_malformed_input() -> None:
    assert validate_split(None, {"dataset": {"examples": ["x"]}}) == []
