from datetime import UTC, datetime
from pathlib import Path

from app.core.contracts import Entity, ProcessingContext
from app.evaluation.calibration import calibrate_intent_threshold, calibrate_slot_threshold
from app.slots.tagger import TaggedSpan
from app.use_cases.loader import load_use_case


def test_calibrate_intent_threshold_picks_best_macro_f1() -> None:
    gold = ["reservation.create", "reservation.create", "none", "none"]
    # Threshold 0.60 separates in-scope (0.85, 0.70) from out-of-scope (0.45, 0.30).
    best = [
        ("reservation.create", 0.85),
        ("reservation.create", 0.70),
        ("reservation.create", 0.45),
        ("none", 0.30),
    ]
    res = calibrate_intent_threshold(gold, best)
    assert res["best_threshold"] >= 0.50
    assert res["macro_f1"] == 1.0
    assert res["false_rejection"] == 0.0
    assert res["none_rejection"] == 1.0


def test_calibrate_slot_threshold_picks_threshold_that_keeps_valid_span() -> None:
    use_case = load_use_case(Path("uses_cases/reservation_management/def.yaml"))
    ctx = ProcessingContext(
        language="en",
        reference_time=datetime(2026, 11, 30, 8, 0, tzinfo=UTC),
        timezone="Africa/Casablanca",
        locale="en_US",
    )
    entities = [
        Entity(
            type="number",
            raw="4",
            value=4,
            start=16,
            end=17,
            extractor="duckling",
        )
    ]
    spans = [TaggedSpan(slot="party_size", start=16, end=17, text="4", score=0.55)]
    raw_ex = {
        "text": "Table for 4 pls",
        "intent": "reservation.create",
        "entities": [{"type": "party_size", "start": 16, "end": 17, "value": 4}],
    }
    res = calibrate_slot_threshold(
        [("reservation.create", spans, entities, ctx, raw_ex)],
        use_case,
        thresholds=[0.40, 0.55, 0.75],
    )
    assert res["best_threshold"] <= 0.55
    assert res["f1"] == 1.0
