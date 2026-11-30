import copy
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.contracts import UseCase

MINIMAL: dict[str, Any] = {
    "name": "reservation_management",
    "version": 1,
    "languages": ["en"],
    "intents": [{"name": "reservation.create"}],
    "entities": [
        {"name": "party_size", "type": "number", "extractor_hint": "duckling"},
        {"name": "booking_date", "type": "date"},
    ],
    "labels": [{"name": "policy_topic", "allowed_values": ["dress_code"]}],
    "slots": {
        "reservation.create": [
            {"name": "party_size", "accepted_entities": ["party_size"], "required": True}
        ]
    },
}


def variant() -> dict[str, Any]:
    return copy.deepcopy(MINIMAL)


def test_minimal_use_case_is_valid() -> None:
    uc = UseCase.model_validate(MINIMAL)
    assert uc.slots_for("reservation.create")[0].required is True


def test_rejects_slot_with_unknown_entity() -> None:
    data = variant()
    data["slots"]["reservation.create"][0]["accepted_entities"] = ["size"]
    with pytest.raises(
        ValidationError, match=r"slots\.reservation\.create\.party_size: unknown entity 'size'"
    ):
        UseCase.model_validate(data)


def test_rejects_slots_for_unknown_intent() -> None:
    data = variant()
    data["slots"]["reservation.fly"] = []
    with pytest.raises(ValidationError, match=r"slots\.reservation\.fly: unknown intent"):
        UseCase.model_validate(data)


def test_rejects_duplicate_intent() -> None:
    data = variant()
    data["intents"].append({"name": "reservation.create"})
    with pytest.raises(ValidationError, match="duplicate intent name: reservation.create"):
        UseCase.model_validate(data)


def test_rejects_entity_label_name_clash() -> None:
    data = variant()
    data["labels"].append({"name": "party_size", "allowed_values": ["x"]})
    clash = "name used by both an entity and a label: party_size"
    with pytest.raises(ValidationError, match=clash):
        UseCase.model_validate(data)


def test_rejects_duplicate_slot_in_intent() -> None:
    data = variant()
    data["slots"]["reservation.create"].append(
        {"name": "party_size", "accepted_entities": ["party_size"]}
    )
    dup = "slots.reservation.create: duplicate slot 'party_size'"
    with pytest.raises(ValidationError, match=dup):
        UseCase.model_validate(data)


def test_rejects_bad_intent_name() -> None:
    data = variant()
    data["intents"] = [{"name": "BookTable"}]
    data["slots"] = {}
    with pytest.raises(ValidationError):
        UseCase.model_validate(data)


def test_rejects_unsupported_language() -> None:
    data = variant()
    data["languages"] = ["ar"]
    with pytest.raises(ValidationError):
        UseCase.model_validate(data)


def test_slots_for_unknown_intent_is_empty() -> None:
    assert UseCase.model_validate(MINIMAL).slots_for("feedback.submit") == []
