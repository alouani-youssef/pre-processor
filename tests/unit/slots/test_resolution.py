from pathlib import Path
from typing import Any

import pytest

from app.core.contracts import Entity, ProcessingContext, SlotStatus
from app.slots import TaggedSpan
from app.slots.resolution import resolve_slots
from app.use_cases.loader import load_use_case

ROOT = Path(__file__).resolve().parents[3]
UC = load_use_case(ROOT / "uses_cases/reservation_management/def.yaml")


def span(text: str, piece: str, slot: str, score: float = 0.9, nth: int = 0) -> TaggedSpan:
    i = -1
    for _ in range(nth + 1):
        i = text.index(piece, i + 1)
    return TaggedSpan(slot=slot, start=i, end=i + len(piece), text=piece, score=score)


def ent(
    text: str,
    piece: str,
    type_: str,
    value: Any,
    fits: dict[str, list[str]] | None = None,
    nth: int = 0,
    **meta: Any,
) -> Entity:
    i = -1
    for _ in range(nth + 1):
        i = text.index(piece, i + 1)
    return Entity(
        type=type_,
        raw=piece,
        value=value,
        start=i,
        end=i + len(piece),
        extractor="t",
        metadata={"fits": fits or {}, **meta},
    )


TEXT = "Book a table for 4 on Friday at 8 PM under Karim"


def booking_entities(size: int = 4, fits: list[str] | None = None) -> list[Entity]:
    return [
        ent(TEXT, "4", "number", size, {"party_size": fits or []}),
        ent(TEXT, "Friday", "date", "2026-12-04", {"booking_date": []}),
        ent(TEXT, "8 PM", "time", "20:00", {"booking_time": []}),
    ]


def test_filled_values_from_entities_and_exact_text(en: ProcessingContext) -> None:
    spans = [
        span(TEXT, "4", "party_size"),
        span(TEXT, "Friday", "booking_date"),
        span(TEXT, "8 PM", "booking_time"),
        span(TEXT, "Karim", "customer_name"),
    ]
    r = resolve_slots("reservation.create", spans, booking_entities(), UC, en)
    s = r.slots
    assert (s["party_size"].value, s["party_size"].status, s["party_size"].type) == (
        4,
        "filled",
        "number",
    )
    assert s["booking_date"].value == "2026-12-04" and s["booking_time"].value == "20:00"
    assert (s["customer_name"].value, s["customer_name"].type) == ("Karim", "person")
    assert s["party_size"].confidence == pytest.approx(0.9) and s["party_size"].source == "entity"
    assert r.missing == []
    assert s["phone"].status == SlotStatus.EMPTY and s["phone"].reason == "not mentioned"


def test_required_not_mentioned_is_missing(en: ProcessingContext) -> None:
    r = resolve_slots(
        "reservation.create", [span(TEXT, "4", "party_size")], booking_entities(), UC, en
    )
    assert r.slots["booking_date"].status == SlotStatus.MISSING
    assert set(r.missing) == {"booking_date", "booking_time", "customer_name"}


def test_below_threshold_is_missing_with_rejected(en: ProcessingContext) -> None:
    r = resolve_slots(
        "reservation.create", [span(TEXT, "4", "party_size", score=0.3)], booking_entities(), UC, en
    )
    slot = r.slots["party_size"]
    assert slot.status == SlotStatus.MISSING and slot.value is None
    assert slot.reason == "below threshold (best 0.30)"
    assert slot.rejected[0].reason == "below threshold 0.50" and slot.rejected[0].value == 4


def test_entity_constraint_makes_it_invalid(en: ProcessingContext) -> None:
    r = resolve_slots(
        "reservation.create",
        [span(TEXT, "4", "party_size")],
        booking_entities(size=80, fits=["max 50"]),
        UC,
        en,
    )
    slot = r.slots["party_size"]
    assert (slot.status, slot.value, slot.reason) == (SlotStatus.INVALID, None, "max 50")
    assert slot.rejected[0].value == 80


def test_slot_constraint_needs_confirmation(en: ProcessingContext) -> None:
    # entity allows up to 50; reservation.create caps party_size at 20 (business rule)
    r = resolve_slots(
        "reservation.create", [span(TEXT, "4", "party_size")], booking_entities(size=25), UC, en
    )
    slot = r.slots["party_size"]
    assert (slot.status, slot.value, slot.reason) == (SlotStatus.NEEDS_CONFIRMATION, 25, "max 20")


def test_typed_span_without_entity_is_rejected(en: ProcessingContext) -> None:
    r = resolve_slots("reservation.create", [span(TEXT, "Friday", "booking_date")], [], UC, en)
    slot = r.slots["booking_date"]
    assert slot.status == SlotStatus.INVALID and slot.reason == 'no date value in "Friday"'


def test_two_close_candidates_are_ambiguous(en: ProcessingContext) -> None:
    text = "at 7 PM or 8 PM"
    spans = [span(text, "7 PM", "booking_time", 0.80), span(text, "8 PM", "booking_time", 0.75)]
    ents = [
        ent(text, "7 PM", "time", "19:00", {"booking_time": []}),
        ent(text, "8 PM", "time", "20:00", {"booking_time": []}),
    ]
    slot = resolve_slots("reservation.create", spans, ents, UC, en).slots["booking_time"]
    assert (slot.status, slot.value) == (SlotStatus.AMBIGUOUS, None)
    assert slot.reason == '"7 PM" vs "8 PM"' and len(slot.rejected) == 2


def test_clear_winner_is_filled_and_loser_rejected(en: ProcessingContext) -> None:
    text = "at 7 PM or 8 PM"
    spans = [span(text, "7 PM", "booking_time", 0.95), span(text, "8 PM", "booking_time", 0.60)]
    ents = [
        ent(text, "7 PM", "time", "19:00", {"booking_time": []}),
        ent(text, "8 PM", "time", "20:00", {"booking_time": []}),
    ]
    slot = resolve_slots("reservation.create", spans, ents, UC, en).slots["booking_time"]
    assert (slot.status, slot.value) == (SlotStatus.FILLED, "19:00")
    assert slot.rejected[0].reason == "lower confidence than the chosen value"


def test_same_value_twice_is_not_ambiguous(en: ProcessingContext) -> None:
    text = "4 people, yes 4"
    spans = [span(text, "4", "party_size", 0.8), span(text, "4", "party_size", 0.78, nth=1)]
    ents = [
        ent(text, "4", "number", 4, {"party_size": []}),
        ent(text, "4", "number", 4, {"party_size": []}, nth=1),
    ]
    assert (
        resolve_slots("reservation.create", spans, ents, UC, en).slots["party_size"].status
        == "filled"
    )


def test_role_slots_and_modification_field(en: ProcessingContext) -> None:
    text = "move REF-1 from 7 PM to 8:30 PM tomorrow"
    spans = [
        span(text, "REF-1", "booking_reference"),
        span(text, "7 PM", "previous_value"),
        span(text, "8:30 PM", "new_value"),
    ]
    ents = [
        ent(text, "REF-1", "reference", "REF-1", {"booking_reference": []}),
        ent(
            text, "from 7 PM to 8:30 PM", "time", {"from": "19:00", "to": "20:30"}, {}, part="range"
        ),
        ent(text, "7 PM", "time", "19:00", {"booking_time": []}, part="endpoint"),
        ent(text, "8:30 PM", "time", "20:30", {"booking_time": []}, part="endpoint"),
    ]
    r = resolve_slots("reservation.modify", spans, ents, UC, en)
    assert (r.slots["previous_value"].value, r.slots["previous_value"].type) == ("19:00", "time")
    assert r.slots["new_value"].value == "20:30"
    assert [(lb.name, lb.value) for lb in r.labels] == [("modification_field", "booking_time")]


def test_date_and_time_change_give_two_fields(en: ProcessingContext) -> None:
    text = "from Friday to Saturday at 9 PM"
    spans = [
        span(text, "Friday", "previous_value"),
        span(text, "Saturday", "new_value"),
        span(text, "9 PM", "new_value"),
    ]
    ents = [
        ent(text, "Friday", "date", "2026-12-04"),
        ent(text, "Saturday", "date", "2026-12-05"),
        ent(text, "9 PM", "time", "21:00"),
    ]
    r = resolve_slots("reservation.modify", spans, ents, UC, en)
    assert sorted(lb.value for lb in r.labels) == ["booking_date", "booking_time"]
    new = r.slots["new_value"]
    assert new.status == "filled" and new.value == {
        "booking_date": "2026-12-05",
        "booking_time": "21:00",
    }
    assert new.type == "date+time"


def test_spans_of_other_intents_are_ignored(en: ProcessingContext) -> None:
    r = resolve_slots("none", [span(TEXT, "4", "party_size")], booking_entities(), UC, en)
    assert r.slots == {} and r.missing == []


def test_bare_digit_prefers_number_over_duckling_time(fr: ProcessingContext) -> None:
    text = "réduire le nombre de convives de 6 à 4"
    spans = [span(text, "6", "previous_value"), span(text, "4", "new_value")]
    ents = [ent(text, "6", "number", 6), ent(text, "4", "number", 4),
            ent(text, "6", "time", "06:00", part="endpoint"),
            ent(text, "4", "time", "04:00", part="endpoint")]
    r = resolve_slots("reservation.modify", spans, ents, UC, fr)
    assert (r.slots["previous_value"].value, r.slots["new_value"].value) == (6, 4)
    assert [lb.value for lb in r.labels] == ["party_size"]
