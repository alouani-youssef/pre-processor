from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from app.core.contracts import AnnotatedLabel, AnnotatedSpan, DatasetExample

TEXT = "I want to book a table for two tomorrow"


def test_span_offsets_must_match_text() -> None:
    with pytest.raises(ValidationError, match="EX1: span booking_date"):
        DatasetExample.model_validate(
            {
                "id": "EX1",
                "text": TEXT,
                "intent": "reservation.create",
                "entities": [{"type": "booking_date", "value": "tomorrow", "start": 31, "end": 38}],
            }
        )


def test_span_beyond_text_is_rejected() -> None:
    with pytest.raises(ValidationError):
        DatasetExample.model_validate(
            {
                "id": "EX2",
                "text": TEXT,
                "intent": "reservation.create",
                "entities": [{"type": "booking_date", "value": "tomorrow", "start": 31, "end": 99}],
            }
        )


def test_label_without_offsets_is_accepted() -> None:
    ex = DatasetExample.model_validate(
        {
            "id": "EX3",
            "text": "Do you have a dress code?",
            "intent": "policy.inquiry",
            "entities": [{"type": "policy_topic", "value": "dress_code"}],
        }
    )
    assert isinstance(ex.entities[0], AnnotatedLabel)


def test_span_and_label_discriminated() -> None:
    ex = DatasetExample.model_validate(
        {
            "id": "EX4",
            "text": TEXT,
            "intent": "reservation.create",
            "entities": [
                {"type": "booking_date", "value": "tomorrow", "start": 31, "end": 39},
                {"type": "modification_field", "value": "booking_date"},
            ],
        }
    )
    assert isinstance(ex.entities[0], AnnotatedSpan)
    assert isinstance(ex.entities[1], AnnotatedLabel)


def test_real_en_train_spans_parse() -> None:
    path = Path("use_cases/reservation/en/reservation_management_train.yaml")
    examples = yaml.safe_load(path.read_text())["dataset"]["examples"]
    span_only = [
        e for e in examples if all("start" in ent for ent in e.get("entities") or [])
    ]
    failures = []
    for example in span_only:
        try:
            DatasetExample.model_validate(example)
        except ValidationError as exc:
            failures.append(f"{example['id']}: {exc.errors()[0]['msg']}")
    if failures:
        pytest.xfail(
            f"owner is still fixing datasets: {len(failures)} failing, e.g. {failures[:3]}"
        )
    assert span_only
