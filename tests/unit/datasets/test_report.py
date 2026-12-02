from pathlib import Path
from typing import Any

from app.datasets.report import coverage
from app.use_cases.loader import load_use_case

ROOT = Path(__file__).resolve().parents[3]
USE_CASE = load_use_case(ROOT / "uses_cases/reservation_management/def.yaml")


def dataset(examples: list[dict[str, Any]]) -> dict[str, Any]:
    return {"dataset": {"examples": examples}}


def booking(i: int, with_date: bool) -> dict[str, Any]:
    entities = [{"type": "party_size", "value": "4", "start": 0, "end": 1}]
    if with_date:
        entities.append({"type": "booking_date", "value": "Friday", "start": 2, "end": 8})
    return {"id": f"A{i}", "intent": "reservation.create", "text": "4 Friday", "entities": entities}


def test_counts_per_intent_and_slot() -> None:
    cov = coverage(dataset([booking(1, True), booking(2, False)]), USE_CASE, split="train")
    assert cov.intents["reservation.create"] == 2
    assert cov.slots[("reservation.create", "party_size")] == 2
    assert cov.slots[("reservation.create", "booking_date")] == 1


def test_role_slots_and_labels_count() -> None:
    ex = {
        "id": "M1",
        "intent": "reservation.modify",
        "text": "from 2 to 3",
        "entities": [
            {"type": "previous_value", "value": "2", "start": 5, "end": 6},
            {"type": "modification_field", "value": "party_size"},
        ],
    }
    cov = coverage(dataset([ex]), USE_CASE, split="train")
    assert cov.slots[("reservation.modify", "previous_value")] == 1
    assert cov.labels[("reservation.modify", "modification_field")] == 1


def test_training_shortfalls() -> None:
    cov = coverage(dataset([booking(i, i < 20) for i in range(45)]), USE_CASE, split="train")
    short = {s.target: s for s in cov.shortfalls}
    # 45 >= 40 per intent; booking_date 20 >= 15; booking_time never annotated
    assert "intent reservation.create" not in short
    assert short["slot reservation.create.booking_time"].have == 0
    assert short["slot reservation.create.booking_time"].want == 15
    assert short["intent reservation.cancel"].want == 40
    assert short["intent none"].want == 30


def test_eval_targets_are_lower() -> None:
    cov = coverage(dataset([booking(i, True) for i in range(25)]), USE_CASE, split="eval")
    short = {s.target for s in cov.shortfalls}
    assert "intent reservation.create" not in short and "intent reservation.cancel" in short
    assert not any(t.startswith("slot ") for t in short)


def test_none_has_a_ceiling() -> None:
    nones = [{"id": f"N{i}", "intent": "none", "text": f"hi {i}"} for i in range(60)]
    short = {s.target: s for s in coverage(dataset(nones), USE_CASE, split="train").shortfalls}
    assert short["intent none"].message == "60 examples, more than the 50 maximum"


def test_slot_counts_annotations_of_any_accepted_entity() -> None:
    ex = {"id": "F1", "intent": "feedback.submit", "text": "great, 5 stars", "entities": [
        {"type": "stated_rating", "value": "5 stars", "start": 7, "end": 14},
        {"type": "feedback_rating", "value": "5"},
    ]}
    cov = coverage(dataset([ex]), USE_CASE, split="train")
    # the slot accepts the stated_rating entity and the feedback_rating label: one example
    assert cov.slots[("feedback.submit", "feedback_rating")] == 1


def test_coverage_survives_malformed_input() -> None:
    malformed = {"dataset": {"examples": ["x", {"intent": ["a"]}]}}
    assert coverage(malformed, USE_CASE, "train").intents == {}


def test_shortfall_message_counts_examples() -> None:
    cov = coverage(dataset([booking(1, True)]), USE_CASE, split="train")
    short = {s.target: s for s in cov.shortfalls}
    assert short["slot reservation.create.booking_time"].message == "0 examples, target 15"


def test_coverage_as_json() -> None:
    cov = coverage(dataset([booking(1, True)]), USE_CASE, split="train")
    js = cov.as_json()
    assert js["intents"]["reservation.create"] == 1
    assert js["slots"]["reservation.create.party_size"] == 1
    assert {"target", "have", "want", "message"} <= set(js["shortfalls"][0])
