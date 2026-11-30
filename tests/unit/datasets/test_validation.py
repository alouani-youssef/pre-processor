import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.datasets.validation import Issue, validate, validate_split
from app.use_cases.loader import load_use_case

ROOT = Path(__file__).resolve().parents[3]
USE_CASE = load_use_case(ROOT / "use_cases/reservation_management.yaml")

BASE: dict[str, Any] = {
    "dataset": {
        "name": "t",
        "version": "1.0",
        "language": "en",
        "entity_schema": {"name": "reservation_management", "version": 3},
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
                (ROOT / f"use_cases/{lang}/reservation_management_{s}.yaml").read_text()
            )
            for s in ("train", "eval")
        }
        for split, data in files.items():
            errors = [i for i in validate(data, USE_CASE) if i.severity == "error"]
            assert errors == [], (lang, split, errors[:5])
        assert validate_split(files["train"], files["eval"]) == []
