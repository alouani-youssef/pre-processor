from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.contracts import (
    DetectedLanguage,
    Entity,
    InferenceRequest,
    InferenceResponse,
    IntentCandidate,
    IntentPrediction,
    LanguageDetection,
    MessageLabel,
    OpenBound,
    RejectedCandidate,
    ResponseMetadata,
    SlotStatus,
    SlotValue,
)

REF = datetime(2026, 11, 30, 8, 0, tzinfo=UTC)


def request(**overrides: Any) -> InferenceRequest:
    data: dict[str, Any] = {
        "text": "Book a table for 3 people tomorrow at 8 PM",
        "reference_time": REF,
        "timezone": "Africa/Casablanca",
    }
    data.update(overrides)
    return InferenceRequest(**data)


def test_entity_matches_spec_example() -> None:
    e = Entity(type="number", raw="3", value=3, start=18, end=19, extractor="duckling")
    assert e.confidence is None and e.role is None and e.metadata == {}


@pytest.mark.parametrize(("start", "end"), [(5, 5), (6, 5)])
def test_entity_rejects_empty_or_reversed_span(start: int, end: int) -> None:
    with pytest.raises(ValidationError):
        Entity(type="number", raw="3", value=3, start=start, end=end, extractor="duckling")


def test_entity_rejects_negative_start() -> None:
    with pytest.raises(ValidationError):
        Entity(type="number", raw="3", value=3, start=-1, end=1, extractor="duckling")


def test_entity_accepts_role() -> None:
    e = Entity(type="number", raw="3", value=3, start=0, end=1, extractor="x", role="previous")
    assert e.role == "previous"
    with pytest.raises(ValidationError):
        Entity(type="number", raw="3", value=3, start=0, end=1, extractor="x", role="old")  # type: ignore[arg-type]


def test_detected_language_accepts_unsupported_code() -> None:
    assert DetectedLanguage(code="ar", confidence=0.97).code == "ar"


def test_intent_prediction_unknown() -> None:
    assert IntentPrediction(intent=None, candidates=[]).intent is None


def test_intent_prediction_intent_must_be_a_candidate() -> None:
    with pytest.raises(ValidationError):
        IntentPrediction(
            intent=IntentCandidate(name="reservation.create", confidence=0.9),
            candidates=[IntentCandidate(name="reservation.cancel", confidence=0.1)],
        )


def test_slot_status_serializes_lowercase() -> None:
    slot = SlotValue(
        value=3, type="number", required=True, status=SlotStatus.FILLED, source="entity"
    )
    assert slot.model_dump(mode="json")["status"] == "filled"


@pytest.mark.parametrize("missing", ["reference_time", "timezone"])
def test_request_requires_reference_time_and_timezone(missing: str) -> None:
    data: dict[str, Any] = {"text": "hi", "reference_time": REF, "timezone": "UTC"}
    del data[missing]
    with pytest.raises(ValidationError):
        InferenceRequest(**data)


def test_request_rejects_naive_reference_time() -> None:
    with pytest.raises(ValidationError):
        request(reference_time=datetime(2026, 11, 30, 8))


def test_request_rejects_unknown_timezone() -> None:
    with pytest.raises(ValidationError):
        request(timezone="Mars/Olympus")


def test_request_rejects_blank_text() -> None:
    with pytest.raises(ValidationError):
        request(text="   ")


def test_request_preserves_original_text() -> None:
    assert request(text="  Book a table ").text == "  Book a table "


def test_request_rejects_unsupported_language() -> None:
    with pytest.raises(ValidationError):
        request(language="ar")


def test_response_round_trips_json() -> None:
    intent = IntentCandidate(name="reservation.create", confidence=0.96)
    response = InferenceResponse(
        text="Book a table for 3 people tomorrow at 8 PM",
        language=DetectedLanguage(code="en", confidence=0.99),
        intent=intent,
        intents=[intent],
        entities=[Entity(type="number", raw="3", value=3, start=17, end=18, extractor="duckling")],
        slots={
            "party_size": SlotValue(
                value=3, type="number", required=True, status=SlotStatus.FILLED, source="entity"
            )
        },
        labels=[MessageLabel(name="policy_topic", value="dress_code")],
        missing_slots=[],
        metadata=ResponseMetadata(model_version="1.0.0", processing_time_ms=18),
    )
    assert InferenceResponse.model_validate_json(response.model_dump_json()) == response


def test_contracts_are_frozen() -> None:
    e = Entity(type="number", raw="3", value=3, start=0, end=1, extractor="duckling")
    with pytest.raises(ValidationError):
        e.start = 2  # type: ignore[misc]


def test_slot_value_carries_diagnostics() -> None:
    slot = SlotValue(
        value=None,
        type="number",
        required=True,
        status=SlotStatus.INVALID,
        confidence=0.4,
        reason="every candidate breaks an entity constraint",
        rejected=[RejectedCandidate(value=80, start=17, end=19, confidence=0.9, reason="max 50")],
    )
    dumped = slot.model_dump(mode="json")
    assert dumped["rejected"][0]["reason"] == "max 50" and dumped["confidence"] == 0.4


def test_non_filled_slot_needs_reason() -> None:
    with pytest.raises(ValidationError, match="slot status 'missing' needs a reason"):
        SlotValue(type="number", required=True, status=SlotStatus.MISSING)


def test_filled_slot_defaults() -> None:
    slot = SlotValue(value=3, type="number", required=True, status=SlotStatus.FILLED)
    assert (slot.confidence, slot.reason, slot.rejected) == (None, None, [])


def test_rejected_candidate_span() -> None:
    with pytest.raises(ValidationError):
        RejectedCandidate(value=1, start=5, end=5, confidence=None, reason="x")


def test_slot_confidence_bounds() -> None:
    with pytest.raises(ValidationError):
        SlotValue(value=3, type="number", required=True, status=SlotStatus.FILLED, confidence=1.2)


def test_open_bound_number() -> None:
    assert OpenBound(min=7).model_dump() == {"min": 7}
    with pytest.raises(ValidationError):
        OpenBound(min=-1)


def test_detection_detected_needs_language() -> None:
    with pytest.raises(ValidationError, match="language must be set exactly when status"):
        LanguageDetection(status="detected", confidence=0.9)


def test_detection_uncertain_has_no_language() -> None:
    with pytest.raises(ValidationError):
        LanguageDetection(status="uncertain", language="en", confidence=0.5)


def test_detection_round_trips() -> None:
    d = LanguageDetection(
        status="detected",
        language="fr",
        confidence=0.95,
        candidates=[DetectedLanguage(code="fr", confidence=0.9)],
    )
    assert LanguageDetection.model_validate_json(d.model_dump_json()) == d
