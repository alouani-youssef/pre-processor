from pathlib import Path
from typing import Any

import pytest

from app.core.contracts import Entity
from app.slots import SlotExample
from app.slots.training import allowed_labels, evaluate, examples_from, split_dev
from app.use_cases.loader import load_use_case

ROOT = Path(__file__).resolve().parents[3]
USE_CASE = load_use_case(ROOT / "uses_cases/reservation_management/def.yaml")


def test_allowed_labels_use_entity_names_and_role_slots() -> None:
    create = allowed_labels(USE_CASE, "reservation.create")
    assert {"party_size", "booking_date", "customer_name"} <= create
    assert "previous_value" not in create
    modify = allowed_labels(USE_CASE, "reservation.modify")
    assert {"previous_value", "new_value", "booking_reference"} <= modify
    feedback = allowed_labels(USE_CASE, "feedback.submit")
    assert "stated_rating" in feedback  # the feedback_rating slot accepts the stated_rating entity
    assert allowed_labels(USE_CASE, "none") == set()


def test_examples_from_dataset() -> None:
    raw = {
        "dataset": {
            "examples": [
                {
                    "id": "A",
                    "intent": "reservation.create",
                    "text": "table for 4",
                    "entities": [
                        {
                            "type": "party_size",
                            "value": "4",
                            "start": 10,
                            "end": 11,
                            "normalized": 4,
                        },
                        {"type": "policy_topic", "value": "dress_code"},
                    ],
                },
            ]
        }
    }

    def extract(text: str) -> list[Entity]:
        return [Entity(type="number", raw="4", value=4, start=10, end=11, extractor="t")]

    ((ex, intent, eid),) = examples_from(raw, extract)
    assert (intent, eid) == ("reservation.create", "A")
    assert ex.spans == [(10, 11, "party_size")] and ex.entities[0].type == "number"


def test_dev_split_keeps_wrapped_variants_together() -> None:
    texts = [f"book a table number {c}" for c in "abcdefghij"]
    texts += [f"please: book a table number {c}" for c in "abcdefghij"]
    examples = [SlotExample(text=t, entities=[]) for t in texts]
    train, dev = split_dev(examples, fraction=0.2)
    dev_texts = {e.text for e in dev}
    assert dev and len(train) + len(dev) == 20
    for t in dev_texts:
        base = t.removeprefix("please: ")
        assert base in dev_texts and f"please: {base}" in dev_texts  # the whole group moved


class FakeTagger:
    def __init__(self, out: dict[str, list[tuple[int, int, str]]]) -> None:
        self.out = out

    def tag(self, text: str, entities: Any, allowed: Any = None) -> list[Any]:
        from app.slots import TaggedSpan

        return [
            TaggedSpan(slot=s, start=a, end=b, text=text[a:b], score=0.9)
            for a, b, s in self.out.get(text, [])
            if allowed is None or s in allowed
        ]


def test_evaluate_per_slot() -> None:
    a = SlotExample(
        text="table for 4 on Friday",
        entities=[],
        spans=[(10, 11, "party_size"), (15, 21, "booking_date")],
    )
    b = SlotExample(text="hi", entities=[], spans=[])
    tagger = FakeTagger(
        {"table for 4 on Friday": [(10, 11, "party_size"), (12, 14, "booking_date")]}
    )
    m = evaluate(tagger, [(a, "reservation.create"), (b, "none")], USE_CASE)
    assert m["per_slot"]["party_size"] == {"precision": 1.0, "recall": 1.0, "f1": 1.0, "support": 1}
    assert m["per_slot"]["booking_date"]["recall"] == 0.0
    assert m["micro"]["f1"] == pytest.approx(0.5)


def test_groups_terminate_on_texts_identical_after_masking() -> None:
    """ "table for 4" and "table for 6" both prepare to "table for 0": they must not point at
    each other (this used to loop forever)."""
    import signal

    from app.slots.training import _groups

    def timeout(*_: object) -> None:
        raise TimeoutError("_groups did not terminate")

    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(5)
    try:
        groups = _groups(["please: table for 4", "table for 4", "table for 6"])
    finally:
        signal.alarm(0)
    assert len(set(groups)) == 1  # one sentence, three variants: one group


def test_short_generic_messages_do_not_merge_unrelated_ones() -> None:
    """ "hello" appears inside many unrelated messages; it must not chain them into one group."""
    from app.slots.training import _groups

    texts = [
        "hello",
        "hello, can I book a table for four on Friday evening",
        "hello, I need to cancel my reservation for tonight please",
        "please: hello, can I book a table for four on Friday evening",
    ]
    g = _groups(texts)
    assert g[1] == g[3]  # a wrapper stays with its base sentence
    assert len({g[0], g[1], g[2]}) == 3  # "hello" links neither unrelated message


def test_evaluate_values_end_to_end() -> None:
    from app.slots.training import evaluate_values

    text = "table for 4 on Friday under Karim"
    ents = [
        Entity(
            type="number",
            raw="4",
            value=4,
            start=10,
            end=11,
            extractor="t",
            metadata={"fits": {"party_size": []}},
        ),
        Entity(
            type="date",
            raw="Friday",
            value="2026-12-04",
            start=15,
            end=21,
            extractor="t",
            metadata={"fits": {"booking_date": []}},
        ),
    ]
    ex = SlotExample(
        text=text,
        entities=ents,
        spans=[(10, 11, "party_size"), (15, 21, "booking_date"), (28, 33, "customer_name")],
    )
    gold = {(10, 11): 4, (15, 21): "2026-12-03", (28, 33): "Karim"}  # date annotated differently
    tagger = FakeTagger({text: [(10, 11, "party_size"), (15, 21, "booking_date")]})
    m = evaluate_values(tagger, [(ex, "reservation.create", gold)], USE_CASE)
    assert m["per_slot"]["party_size"] == {"correct": 1, "wrong": 0, "not_filled": 0, "total": 1}
    assert m["per_slot"]["booking_date"]["wrong"] == 1
    assert m["per_slot"]["customer_name"]["not_filled"] == 1
    assert m["accuracy"] == pytest.approx(1 / 3)
    assert m["states"]["filled"] >= 2 and m["states"]["missing"] >= 1


def test_evaluate_values_rating_dict_is_one_value() -> None:
    from app.slots.training import evaluate_values

    text = "great evening, 10/10"
    ents = [Entity(type="rating", raw="10/10", value={"value": 10, "scale": 10}, start=15,
                   end=20, extractor="t", metadata={"fits": {"stated_rating": []}})]
    ex = SlotExample(text=text, entities=ents, spans=[(15, 20, "stated_rating")])
    tagger = FakeTagger({text: [(15, 20, "stated_rating")]})
    m = evaluate_values(tagger, [(ex, "feedback.submit", {(15, 20): {"value": 10, "scale": 10}})],
                        USE_CASE)
    assert m["per_slot"]["feedback_rating"]["correct"] == 1
