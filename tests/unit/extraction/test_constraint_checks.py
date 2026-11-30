from typing import Any

from app.core.contracts import Entity, EntityDefinition, ProcessingContext
from app.extraction.constraints import check


def ent(type_: str, value: Any, **meta: Any) -> Entity:
    return Entity(type=type_, raw="x", value=value, start=0, end=1, extractor="t", metadata=meta)


def definition(name: str, type_: str, **extra: Any) -> EntityDefinition:
    return EntityDefinition.model_validate({"name": name, "type": type_, **extra})


PARTY = definition("party_size", "number", constraints={"min": 1, "max": 50, "integer": True})


def fits(entity: Entity, defs: list[EntityDefinition], ctx: ProcessingContext) -> Any:
    (checked,) = check([entity], defs, ctx)
    return checked.metadata["fits"]


def test_number_within_bounds(en: ProcessingContext) -> None:
    assert fits(ent("number", 4), [PARTY], en) == {"party_size": []}


def test_number_violations(en: ProcessingContext) -> None:
    assert fits(ent("number", 80), [PARTY], en) == {"party_size": ["max 50"]}
    assert fits(ent("number", 0.5), [PARTY], en) == {"party_size": ["min 1", "integer"]}
    assert fits(ent("number", -33291), [PARTY], en) == {"party_size": ["min 1"]}


def test_only_definitions_of_the_same_type(en: ProcessingContext) -> None:
    (checked,) = check([ent("email", "a@b.co")], [PARTY], en)
    assert checked.metadata.get("fits") == {}


def test_date_relative_to_reference_date(en: ProcessingContext) -> None:
    # reference time 2026-11-30T08:00Z, Africa/Casablanca → reference date 2026-11-30
    d = definition("visit", "date", constraints={"not_after": "reference_date"})
    assert fits(ent("date", "2026-11-30"), [d], en) == {"visit": []}
    assert fits(ent("date", "2026-12-01"), [d], en) == {"visit": ["not_after 2026-11-30"]}
    ahead = definition("booking_date", "date", constraints={"max_days_ahead": 30})
    assert fits(ent("date", "2027-02-01"), [ahead], en) == {"booking_date": ["max_days_ahead 30"]}


def test_date_range_checks_both_ends(en: ProcessingContext) -> None:
    d = definition("booking_date", "date", constraints={"not_before": "reference_date"})
    value = {"from": "2026-11-29", "to": "2026-12-02"}
    assert fits(ent("date", value), [d], en) == {"booking_date": ["not_before 2026-11-30"]}


def test_time_window_and_step(en: ProcessingContext) -> None:
    t = definition("booking_time", "time", constraints={"between": ["12:00", "23:00"],
                                                        "step_minutes": 15})
    assert fits(ent("time", "19:30"), [t], en) == {"booking_time": []}
    assert fits(ent("time", "04:00"), [t], en) == {"booking_time": ["between 12:00-23:00"]}
    assert fits(ent("time", "19:10"), [t], en) == {"booking_time": ["step_minutes 15"]}
    assert fits(ent("time", {"from": "19:00", "to": None}), [t], en) == {"booking_time": []}


def test_phone_validity_and_regions(en: ProcessingContext) -> None:
    p = definition("phone", "phone", constraints={"allowed_regions": ["MA", "FR"]})
    assert fits(ent("phone", "+212612345678", valid=True, region="MA"), [p], en) == {"phone": []}
    assert fits(ent("phone", "+1555", valid=False, region=None), [p], en) == {
        "phone": ["invalid phone number", "allowed_regions MA, FR"]
    }


def test_reference_pattern(en: ProcessingContext) -> None:
    r = definition("booking_reference", "reference", constraints={"pattern": "^[A-Z]+-\\d+$"})
    assert fits(ent("reference", "REF-1"), [r], en) == {"booking_reference": []}
    assert fits(ent("reference", "BK-2026-1042"), [r], en) == {"booking_reference": ["pattern"]}


def test_rating_scales(en: ProcessingContext) -> None:
    r = definition("stated_rating", "rating", constraints={"scales": [5, 10]})
    assert fits(ent("rating", {"value": 4, "scale": 5}), [r], en) == {"stated_rating": []}
    assert fits(ent("rating", {"value": 4, "scale": 20}), [r], en) == {
        "stated_rating": ["scales 5, 10"]
    }


def test_status_allowed_values(en: ProcessingContext) -> None:
    s = definition("reservation_status", "status", allowed_values=["confirmed", "pending"])
    assert fits(ent("status", "pending"), [s], en) == {"reservation_status": []}
    assert fits(ent("status", "lost"), [s], en) == {"reservation_status": ["allowed_values"]}


def test_entity_without_constraints_fits(en: ProcessingContext) -> None:
    d = definition("booking_date", "date")
    assert fits(ent("date", "2026-12-01"), [d], en) == {"booking_date": []}


def test_original_entity_unchanged(en: ProcessingContext) -> None:
    e = ent("number", 4)
    check([e], [PARTY], en)
    assert "fits" not in e.metadata
