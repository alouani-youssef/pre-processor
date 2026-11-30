from typing import Any

from app.core.contracts import Entity, EntityDefinition, ProcessingContext
from app.evaluation.entities import evaluate, format_report


class Fake:
    name = "fake"

    def __init__(self, out: dict[str, list[Entity]]) -> None:
        self.out = out

    def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]:
        return self.out.get(text, [])


def ent(type_: str, start: int, end: int, value: Any, extractor: str = "fake") -> Entity:
    return Entity(type=type_, raw="x", value=value, start=start, end=end, extractor=extractor)


DEFS = [
    EntityDefinition.model_validate({"name": "party_size", "type": "number"}),
    EntityDefinition.model_validate({"name": "booking_date", "type": "date"}),
    EntityDefinition.model_validate({"name": "stated_rating", "type": "rating"}),
    EntityDefinition.model_validate({"name": "customer_name", "type": "person"}),
]


def test_scorecard_counts_exact_overlap_and_value(en: ProcessingContext) -> None:
    text = "table for 4 on Dec 15, rate 4/5, I'm Ann"
    annotations = [
        {"type": "party_size", "value": "4", "start": 10, "end": 11, "normalized": 4},
        {
            "type": "booking_date",
            "value": "Dec 15",
            "start": 15,
            "end": 21,
            "normalized": "2026-12-15",
        },
        {"type": "feedback_rating", "value": "4/5", "start": 28, "end": 31, "normalized": 4},
        {"type": "customer_name", "value": "Ann", "start": 37, "end": 40},
        {"type": "previous_value", "value": "4", "start": 10, "end": 11},
    ]
    fake = Fake(
        {
            text: [
                ent("number", 10, 11, 4),
                ent("date", 12, 21, "2026-12-15"),  # overlaps, not exact
                ent("rating", 28, 31, {"value": 4, "scale": 5}),
            ]
        }
    )
    report = evaluate([(en, {"text": text, "entities": annotations})], [fake], DEFS)
    rows = report.rows
    assert (
        rows["party_size"].annotated,
        rows["party_size"].exact,
        rows["party_size"].value_ok,
    ) == (1, 1, 1)
    assert (rows["booking_date"].exact, rows["booking_date"].overlapping) == (0, 1)
    # the value is judged on overlapping entities too: the tagger picks the tokens later
    assert (rows["booking_date"].value_checked, rows["booking_date"].value_ok) == (1, 1)
    assert rows["stated_rating"].exact == 1 and rows["stated_rating"].value_ok == 1
    assert "customer_name" not in rows and "previous_value" not in rows


def test_wrong_value_is_counted(en: ProcessingContext) -> None:
    text = "at 7 PM"
    annotations = [{"type": "party_size", "value": "7", "start": 3, "end": 4, "normalized": 7}]
    fake = Fake({text: [ent("number", 3, 4, 19)]})
    row = evaluate([(en, {"text": text, "entities": annotations})], [fake], DEFS).rows["party_size"]
    assert (row.exact, row.value_ok) == (1, 0)


def test_rejected_reasons_are_reported(en: ProcessingContext) -> None:
    text = "REF-33291"
    fake = Fake(
        {
            text: [
                ent("reference", 0, 9, "REF-33291", "pattern.reference"),
                ent("number", 3, 9, -33291, "duckling"),
            ]
        }
    )
    report = evaluate([(en, {"text": text, "entities": []})], [fake], DEFS)
    assert report.rejected == {"number lost to reference": 1}


def test_format_report_is_a_table(en: ProcessingContext) -> None:
    text = "for 4"
    annotations = [{"type": "party_size", "value": "4", "start": 4, "end": 5, "normalized": 4}]
    report = evaluate(
        [(en, {"text": text, "entities": annotations})],
        [Fake({text: [ent("number", 4, 5, 4)]})],
        DEFS,
    )
    out = format_report(report)
    assert "party_size" in out and "100.0%" in out


def test_pattern_values_fall_back_to_the_annotated_text(en: ProcessingContext) -> None:
    defs = [
        EntityDefinition.model_validate({"name": "email", "type": "email"}),
        EntityDefinition.model_validate({"name": "booking_reference", "type": "reference"}),
    ]
    text = "Ann@X.com ref-1"
    annotations = [
        {"type": "email", "value": "Ann@X.com", "start": 0, "end": 9},
        {"type": "booking_reference", "value": "ref-1", "start": 10, "end": 15},
    ]
    fake = Fake({text: [ent("email", 0, 9, "ann@x.com"), ent("reference", 10, 15, "REF-1")]})
    rows = evaluate([(en, {"text": text, "entities": annotations})], [fake], defs).rows
    assert (rows["email"].value_checked, rows["email"].value_ok) == (1, 1)
    assert (rows["booking_reference"].value_checked, rows["booking_reference"].value_ok) == (1, 1)


def test_phone_value_is_not_compared_to_raw_text(en: ProcessingContext) -> None:
    defs = [EntityDefinition.model_validate({"name": "phone", "type": "phone"})]
    text = "0612345678"
    annotations = [{"type": "phone", "value": "0612345678", "start": 0, "end": 10}]
    fake = Fake({text: [ent("phone", 0, 10, "+212612345678")]})
    row = evaluate([(en, {"text": text, "entities": annotations})], [fake], defs).rows["phone"]
    assert (row.exact, row.value_checked) == (1, 0)


def test_cli_explains_unreachable_duckling(capsys: Any, monkeypatch: Any) -> None:
    from app.evaluation.entities import main

    monkeypatch.setenv("DUCKLING_URL", "http://duckling.invalid:8000")
    from settings import get_settings

    get_settings.cache_clear()
    try:
        code = main(["--split", "eval", "--language", "en"])
    finally:
        get_settings.cache_clear()
    err = capsys.readouterr().err
    assert code == 1
    assert "Duckling is not reachable at http://duckling.invalid:8000" in err
    assert "DUCKLING_URL=http://localhost:8000" in err
    assert "Traceback" not in err


def test_cli_duckling_url_option(capsys: Any) -> None:
    from app.evaluation.entities import main

    code = main(["--duckling-url", "http://duckling.invalid:8000", "--language", "en"])
    assert code == 1 and "http://duckling.invalid:8000" in capsys.readouterr().err


def test_rating_compares_value_and_scale(en: ProcessingContext) -> None:
    text = "10/10 and 4/5"
    annotations = [
        {
            "type": "stated_rating",
            "value": "10/10",
            "start": 0,
            "end": 5,
            "normalized": {"value": 10, "scale": 10},
        },
        {
            "type": "stated_rating",
            "value": "4/5",
            "start": 10,
            "end": 13,
            "normalized": {"value": 4, "scale": 5},
        },
    ]
    fake = Fake(
        {
            text: [
                ent("rating", 0, 5, {"value": 10, "scale": 5}),  # wrong scale
                ent("rating", 10, 13, {"value": 4, "scale": 5}),
            ]
        }
    )
    row = evaluate([(en, {"text": text, "entities": annotations})], [fake], DEFS).rows[
        "stated_rating"
    ]
    assert (row.value_checked, row.value_ok) == (2, 1)
