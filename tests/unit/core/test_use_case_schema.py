import copy
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.contracts import NumberConstraints, UseCase
from app.use_cases.loader import load_use_case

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


def test_none_intent_is_built_in() -> None:
    names = [i.name for i in UseCase.model_validate(MINIMAL).intents]
    assert names == ["reservation.create", "none"]


def test_declaring_none_is_rejected() -> None:
    data = variant()
    data["intents"].append({"name": "none"})
    with pytest.raises(ValidationError, match="'none' is built in"):
        UseCase.model_validate(data)


def test_none_intent_takes_no_slots() -> None:
    data = variant()
    data["slots"]["none"] = []
    with pytest.raises(ValidationError, match="slots.none: the none intent takes no slots"):
        UseCase.model_validate(data)


def test_thresholds_default_and_bounds() -> None:
    t = UseCase.model_validate(MINIMAL).thresholds
    assert (t.language, t.intent, t.slot) == (0.80, 0.50, 0.50)
    data = variant()
    data["thresholds"] = {"slot": 1.5}
    with pytest.raises(ValidationError):
        UseCase.model_validate(data)


def test_entity_constraints_are_typed() -> None:
    data = variant()
    data["entities"][0]["constraints"] = {"min": 1, "max": 50, "integer": True}
    c = UseCase.model_validate(data).entities[0].constraints
    assert isinstance(c, NumberConstraints) and c.max == 50


def test_entity_constraint_typo_is_rejected() -> None:
    data = variant()
    data["entities"][0]["constraints"] = {"maxx": 50}
    with pytest.raises(ValidationError, match="unknown constraint key 'maxx' for type 'number'"):
        UseCase.model_validate(data)


def test_slot_constraint_may_tighten() -> None:
    data = variant()
    data["entities"][0]["constraints"] = {"min": 1, "max": 50}
    data["slots"]["reservation.create"][0]["constraints"] = {"max": 20}
    slot = UseCase.model_validate(data).slots_for("reservation.create")[0]
    assert slot.constraints == {"max": 20}


def test_slot_constraint_may_not_loosen() -> None:
    data = variant()
    data["entities"][0]["constraints"] = {"min": 1, "max": 50}
    data["slots"]["reservation.create"][0]["constraints"] = {"max": 80}
    with pytest.raises(ValidationError, match="constraint 'max' loosens entity 'party_size'"):
        UseCase.model_validate(data)


def test_slot_constraint_must_fit_every_accepted_entity() -> None:
    data = variant()
    data["slots"]["reservation.create"].append(
        {
            "name": "new_value",
            "accepted_entities": ["party_size", "booking_date"],
            "accepts_roles": ["new"],
            "constraints": {"max": 20},
        }
    )
    with pytest.raises(
        ValidationError,
        match=r"slots\.reservation\.create\.new_value: .*'max'.*entity 'booking_date'",
    ):
        UseCase.model_validate(data)


def test_slot_accepts_labels() -> None:
    data = variant()
    data["slots"]["reservation.create"].append(
        {"name": "topic", "accepted_labels": ["policy_topic"]}
    )
    slot = UseCase.model_validate(data).slots_for("reservation.create")[1]
    assert slot.accepted_labels == ["policy_topic"] and slot.accepted_entities == []


def test_slot_unknown_label_is_rejected() -> None:
    data = variant()
    data["slots"]["reservation.create"][0]["accepted_labels"] = ["nope"]
    with pytest.raises(ValidationError, match="unknown label 'nope'"):
        UseCase.model_validate(data)


def test_slot_needs_entity_or_label() -> None:
    data = variant()
    data["slots"]["reservation.create"].append({"name": "x"})
    with pytest.raises(ValidationError, match="accepts no entity or label"):
        UseCase.model_validate(data)


def test_rating_type_is_accepted() -> None:
    data = variant()
    data["entities"].append(
        {"name": "stated_rating", "type": "rating", "constraints": {"scales": [5, 10]}}
    )
    UseCase.model_validate(data)


def _status(**extra: Any) -> dict[str, Any]:
    return {"name": "reservation_status", "type": "status", **extra}


def test_status_aliases() -> None:
    data = variant()
    data["entities"].append(
        _status(
            allowed_values=["confirmed", "pending"],
            aliases={"en": {"approved": "confirmed"}, "fr": {"en attente": "pending"}},
        )
    )
    status = UseCase.model_validate(data).entities[-1]
    assert status.aliases == {"en": {"approved": "confirmed"}, "fr": {"en attente": "pending"}}


def test_alias_target_must_be_allowed() -> None:
    data = variant()
    data["entities"].append(
        _status(allowed_values=["confirmed"], aliases={"en": {"approved": "confirmd"}})
    )
    with pytest.raises(ValidationError, match="'approved' maps to unknown value 'confirmd'"):
        UseCase.model_validate(data)


def test_alias_language_must_be_supported() -> None:
    data = variant()
    data["entities"].append(
        _status(allowed_values=["confirmed"], aliases={"ar": {"مؤكد": "confirmed"}})
    )
    with pytest.raises(ValidationError):
        UseCase.model_validate(data)


def test_aliases_only_on_status() -> None:
    data = variant()
    data["entities"][1]["aliases"] = {"en": {"tmrw": "tomorrow"}}
    with pytest.raises(ValidationError, match="aliases are only allowed on status entities"):
        UseCase.model_validate(data)


def test_status_needs_allowed_values() -> None:
    data = variant()
    data["entities"].append(_status())
    with pytest.raises(ValidationError, match="status entities need allowed_values"):
        UseCase.model_validate(data)


def test_description_on_entities_and_labels() -> None:
    data = variant()
    data["entities"][0]["description"] = "Guests"
    data["labels"][0]["description"] = "Topic"
    uc = UseCase.model_validate(data)
    assert uc.entities[0].description == "Guests" and uc.labels[0].description == "Topic"


def test_dumped_use_case_round_trips() -> None:
    uc = UseCase.model_validate(MINIMAL)
    assert UseCase.model_validate(uc.model_dump()) == uc
    assert UseCase.model_validate_json(uc.model_dump_json()) == uc


def test_label_only_slot_rejects_constraints() -> None:
    data = variant()
    data["slots"]["reservation.create"].append(
        {"name": "topic", "accepted_labels": ["policy_topic"], "constraints": {"maxx": 3}}
    )
    with pytest.raises(ValidationError, match="constraints need an accepted entity"):
        UseCase.model_validate(data)


def test_label_groups_map_every_value_once() -> None:
    data = variant()
    data["labels"][0] = {
        "name": "policy_topic",
        "allowed_values": ["dress_code", "pet_policy", "deposit"],
        "groups": {"house_rules": ["dress_code"], "animals": ["pet_policy"], "money": ["deposit"]},
    }
    label = UseCase.model_validate(data).labels[0]
    assert label.group_of("pet_policy") == "animals"
    assert label.group_values == ["animals", "house_rules", "money"]


def test_label_groups_must_cover_every_value() -> None:
    data = variant()
    data["labels"][0] = {
        "name": "policy_topic",
        "allowed_values": ["dress_code", "deposit"],
        "groups": {"house_rules": ["dress_code"]},
    }
    with pytest.raises(ValidationError, match="policy_topic: values without a group: deposit"):
        UseCase.model_validate(data)


def test_label_groups_reject_unknown_or_repeated_values() -> None:
    data = variant()
    data["labels"][0] = {
        "name": "policy_topic",
        "allowed_values": ["dress_code"],
        "groups": {"a": ["dress_code", "nope"], "b": ["dress_code"]},
    }
    with pytest.raises(ValidationError, match="policy_topic: unknown value 'nope' in groups"):
        UseCase.model_validate(data)
    data["labels"][0]["groups"] = {"a": ["dress_code"], "b": ["dress_code"]}
    with pytest.raises(ValidationError, match="'dress_code' is in more than one group"):
        UseCase.model_validate(data)


def test_label_without_groups() -> None:
    label = UseCase.model_validate(MINIMAL).labels[0]
    assert label.groups is None and label.group_of("dress_code") is None


# --- document use cases (J2) ---

ROOT = Path(__file__).resolve().parents[3]


def _doc() -> dict[str, Any]:
    return {
        "name": "d",
        "version": 1,
        "languages": ["en"],
        "intents": [{"name": "doc.posting"}],
        "entities": [],
        "input_fields": ["title"],
        "segments": {"labels": ["about", "req_must"]},
        "labels": [
            {
                "name": "level",
                "allowed_values": ["high", "unstated"],
                "unstated": "unstated",
                "applies_to": ["doc.posting"],
                "input": {"fields": ["title", "text"]},
                "rules": {"file": "rules.yaml"},
            }
        ],
        "dictionaries": {"skills": {"file": "skills.yaml"}},
    }


def _label(**overrides: Any) -> dict[str, Any]:
    return {"labels": [{**_doc()["labels"][0], **overrides}]}


def test_document_use_case_validates() -> None:
    uc = UseCase.model_validate(_doc())
    assert uc.is_document
    assert uc.segments is not None and uc.segments.labels == ["about", "req_must"]
    assert uc.segments.splitter == "lines"
    assert uc.label_input("level").fields == ["title", "text"]
    rules = uc.labels[0].rules
    assert rules is not None and rules.key is None
    assert uc.dictionaries["skills"].file == "skills.yaml"


def test_label_input_defaults_to_text() -> None:
    data = _doc()
    del data["labels"][0]["input"]
    uc = UseCase.model_validate(data)
    assert uc.label_input("level").fields == ["text"]
    assert uc.label_input("level").segments is None


def test_message_use_case_is_not_document() -> None:
    uc = UseCase.model_validate(MINIMAL)
    assert not uc.is_document
    assert uc.input_fields == [] and uc.dictionaries == {}
    assert uc.labels[0].applies_to == [] and uc.labels[0].unstated is None


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"segments": {"labels": ["about"]}}, "at least 2"),
        ({"segments": {"labels": ["about", "unknown"]}}, "unknown"),
        ({"segments": {"labels": ["about", "about"]}}, "duplicate"),
        ({"input_fields": ["text"]}, "text"),
        ({"input_fields": ["title", "title"]}, "duplicate"),
        (_label(unstated="maybe"), "unstated"),
        (_label(applies_to=["doc.other"]), "applies_to"),
        (_label(applies_to=["none"]), "applies_to"),
        (_label(input={"fields": ["salary"]}), "input field"),
        (_label(input={"fields": []}), "fields"),
        (_label(input={"fields": ["title"], "segments": ["benefits"]}), "segment"),
        (
            {"segments": None, **_label(input={"fields": ["text"], "segments": ["about"]})},
            "segment",
        ),
    ],
)
def test_document_contract_errors(patch: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        UseCase.model_validate({**_doc(), **patch})


def test_registered_message_use_cases_still_load() -> None:
    for name in ("reservation_management", "complaint_management"):
        uc = load_use_case(ROOT / "uses_cases" / name / "def.yaml")
        assert not uc.is_document


def test_use_case_precision_target_default() -> None:
    assert UseCase.model_validate(variant()).precision_target == 0.90
    for bad in (0, 1.5):
        with pytest.raises(ValidationError):
            UseCase.model_validate({**variant(), "precision_target": bad})
