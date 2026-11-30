from datetime import date
from typing import get_args

import pytest
from pydantic import ValidationError

from app.core.contracts import (
    CONSTRAINT_MODELS,
    DateConstraints,
    EmailConstraints,
    EntityType,
    NumberConstraints,
    PhoneConstraints,
    RatingConstraints,
    loosened_keys,
    parse_constraints,
)


def test_parses_number_constraints() -> None:
    c = parse_constraints("number", {"min": 1, "max": 50, "integer": True})
    assert isinstance(c, NumberConstraints) and c.max == 50


def test_unknown_key_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown constraint key 'maxx' for type 'number'"):
        parse_constraints("number", {"maxx": 20})


def test_key_of_another_type_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown constraint key 'max' for type 'date'"):
        parse_constraints("date", {"max": 3})


def test_email_and_status_take_no_keys() -> None:
    assert parse_constraints("email", {}) == EmailConstraints()
    with pytest.raises(ValueError):
        parse_constraints("status", {"values": ["x"]})


def test_min_above_max_is_rejected() -> None:
    with pytest.raises(ValidationError):
        parse_constraints("number", {"min": 10, "max": 2})


def test_length_bounds_must_be_ordered() -> None:
    with pytest.raises(ValidationError):
        parse_constraints("text", {"min_length": 10, "max_length": 2})


def test_date_accepts_reference_date_literal() -> None:
    c = parse_constraints("date", {"not_after": "reference_date", "not_before": "2026-01-01"})
    assert isinstance(c, DateConstraints)
    assert c.not_after == "reference_date" and c.not_before == date(2026, 1, 1)


def test_date_literal_bounds_must_be_ordered() -> None:
    with pytest.raises(ValidationError):
        parse_constraints("date", {"not_before": "2026-12-01", "not_after": "2026-01-01"})


def test_time_between_must_be_hh_mm() -> None:
    assert parse_constraints("time", {"between": ["18:00", "23:00"]})
    with pytest.raises(ValidationError):
        parse_constraints("time", {"between": ["7pm", "23:00"]})


def test_phone_region_must_be_iso_alpha2() -> None:
    c = parse_constraints("phone", {"default_region": "MA"})
    assert isinstance(c, PhoneConstraints) and c.default_region == "MA"
    with pytest.raises(ValidationError):
        parse_constraints("phone", {"default_region": "morocco"})


def test_reference_pattern_must_compile() -> None:
    with pytest.raises(ValidationError):
        parse_constraints("reference", {"pattern": "^[A-Z"})


def test_rating_scales() -> None:
    c = parse_constraints("rating", {"scales": [5, 10]})
    assert isinstance(c, RatingConstraints) and c.scales == [5, 10]
    with pytest.raises(ValidationError):
        parse_constraints("rating", {"scales": [1]})
    with pytest.raises(ValidationError):
        parse_constraints("rating", {"scales": []})


def test_every_type_has_a_model() -> None:
    assert set(CONSTRAINT_MODELS) == set(get_args(EntityType))
    assert "rating" in get_args(EntityType)


def test_loosening_upper_and_lower_bounds() -> None:
    entity = NumberConstraints(min=1, max=50)
    assert loosened_keys(entity, NumberConstraints(max=20)) == []
    assert loosened_keys(entity, NumberConstraints(min=0, max=60)) == ["max", "min"]


def test_bound_absent_on_entity_is_not_loosening() -> None:
    assert loosened_keys(NumberConstraints(), NumberConstraints(max=20)) == []
