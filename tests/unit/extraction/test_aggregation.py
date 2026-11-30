from typing import Any

from app.core.contracts import Entity
from app.extraction.aggregation import resolve


def ent(type_: str, start: int, end: int, value: Any, extractor: str) -> Entity:
    return Entity(
        type=type_, raw="x" * (end - start), value=value, start=start, end=end, extractor=extractor
    )


def kept(entities: list[Entity]) -> list[tuple[str, str]]:
    return [(e.type, e.extractor) for e in entities]


def test_reference_beats_duckling_number_inside_it() -> None:
    # "REF-33291": Duckling reads "-33291" at [3:9]
    ref = ent("reference", 0, 9, "REF-33291", "pattern.reference")
    neg = ent("number", 3, 9, -33291, "duckling")
    result = resolve([neg, ref])
    assert kept(result.entities) == [("reference", "pattern.reference")]
    (rejected,) = result.rejected
    assert rejected.entity == neg and rejected.beaten_by == ref
    assert rejected.reason == "overlaps reference 'xxxxxxxxx' (pattern.reference)"


def test_rating_beats_duckling_date_and_number() -> None:
    rating = ent("rating", 10, 13, {"value": 4, "scale": 5}, "pattern.rating")
    date = ent("date", 10, 13, "2027-05-04", "duckling")
    number = ent("number", 10, 13, 0.8, "duckling")
    result = resolve([date, number, rating])
    assert kept(result.entities) == [("rating", "pattern.rating")]
    assert len(result.rejected) == 2


def test_same_extractor_candidates_never_compete() -> None:
    four = ent("number", 10, 11, 4, "duckling")
    time = ent("time", 10, 20, "04:00", "duckling")
    date = ent("date", 10, 20, "2026-12-01", "duckling")
    result = resolve([four, time, date])
    assert len(result.entities) == 3 and result.rejected == []


def test_duplicates_are_merged_with_provenance() -> None:
    a = ent("number", 0, 1, 4, "duckling")
    b = ent("number", 0, 1, 4, "pattern.other")
    result = resolve([b, a])
    (merged,) = result.entities
    assert merged.extractor == "duckling"
    assert merged.metadata["also_found_by"] == ["pattern.other"]
    assert result.rejected == []


def test_equal_rank_overlap_keeps_both() -> None:
    a = ent("status", 0, 5, "pending", "dictionary.status")
    b = ent("status", 3, 9, "seated", "dictionary.other")
    result = resolve([a, b], precedence=["dictionary.status|dictionary.other"])
    assert len(result.entities) == 2 and result.rejected == []


def test_non_overlapping_all_kept_sorted() -> None:
    email = ent("email", 20, 30, "a@b.co", "pattern.email")
    phone = ent("phone", 0, 10, "+212612345678", "pattern.phone")
    result = resolve([email, phone])
    assert [e.start for e in result.entities] == [0, 20]


def test_unknown_extractor_ranks_last() -> None:
    ref = ent("reference", 0, 9, "REF-1", "pattern.reference")
    odd = ent("thing", 0, 9, "?", "mystery")
    result = resolve([odd, ref])
    assert kept(result.entities) == [("reference", "pattern.reference")]
