from typing import Any

from app.core.contracts import Entity, ProcessingContext
from app.extraction.patterns import (
    EmailExtractor,
    PhoneExtractor,
    RatingExtractor,
    ReferenceExtractor,
)


def found(entities: list[Entity], text: str) -> list[tuple[str, Any]]:
    return [(text[e.start : e.end], e.value) for e in entities]


# --- references ---


def test_prefixed_references(en: ProcessingContext) -> None:
    text = "Booking REF-33214 and BK-2026-1042, also ref-90124."
    assert found(ReferenceExtractor().extract(text, en), text) == [
        ("REF-33214", "REF-33214"),
        ("BK-2026-1042", "BK-2026-1042"),
        ("ref-90124", "REF-90124"),
    ]


def test_cued_digit_reference(en: ProcessingContext, fr: ProcessingContext) -> None:
    text = "My confirmation number is 482913"
    assert found(ReferenceExtractor().extract(text, en), text) == [("482913", "482913")]
    text_fr = "Dossier n° 55123 svp"
    assert found(ReferenceExtractor().extract(text_fr, fr), text_fr) == [("55123", "55123")]


def test_bare_digits_are_not_references(en: ProcessingContext) -> None:
    assert ReferenceExtractor().extract("a table for 4 at 482913", en) == []


def test_lowercase_words_with_dash_digits_are_not_references(fr: ProcessingContext) -> None:
    assert ReferenceExtractor().extract("pour-4 personnes", fr) == []


def test_reference_metadata(en: ProcessingContext) -> None:
    (e,) = ReferenceExtractor().extract("REF-33214", en)
    assert (e.type, e.extractor, e.metadata["form"]) == (
        "reference",
        "pattern.reference",
        "prefixed",
    )


# --- emails ---


def test_email_lowercased_without_trailing_dot(en: ProcessingContext) -> None:
    text = "Write to John.Smith@Example.com."
    (e,) = EmailExtractor().extract(text, en)
    assert (text[e.start : e.end], e.value, e.type) == (
        "John.Smith@Example.com",
        "john.smith@example.com",
        "email",
    )


# --- phones ---


def test_moroccan_local_number(fr: ProcessingContext) -> None:
    text = "Appelez le 0612345678 merci"
    (e,) = PhoneExtractor().extract(text, fr)
    assert (text[e.start : e.end], e.value, e.metadata["valid"]) == (
        "0612345678",
        "+212612345678",
        True,
    )


def test_international_formats(en: ProcessingContext) -> None:
    text = "call +1 (415) 555-0138 or +212600123456"
    got = found(PhoneExtractor().extract(text, en), text)
    assert got == [("+1 (415) 555-0138", "+14155550138"), ("+212600123456", "+212600123456")]


def test_unparsable_phone_is_kept_invalid(en: ProcessingContext) -> None:
    text = "call 555-9021"
    (e,) = PhoneExtractor().extract(text, en)
    assert text[e.start : e.end] == "555-9021" and e.metadata["valid"] is False


def test_references_dates_and_small_numbers_are_not_phones(en: ProcessingContext) -> None:
    text = "REF-33291 on 2026-12-15 for 4 people at 7:30, BK-2026-1042"
    assert PhoneExtractor().extract(text, en) == []


def test_phone_region_is_configurable(en: ProcessingContext) -> None:
    (e,) = PhoneExtractor(default_region="FR").extract("0612345678", en)
    assert e.value == "+33612345678"


# --- ratings ---


def test_rating_forms(en: ProcessingContext) -> None:
    text = "5 stars, 10/10, 4.5/5, 1 star, 2 out of 5 stars, 3/5"
    assert found(RatingExtractor().extract(text, en), text) == [
        ("5 stars", {"value": 5, "scale": 5}),
        ("10/10", {"value": 10, "scale": 10}),
        ("4.5/5", {"value": 4.5, "scale": 5}),
        ("1 star", {"value": 1, "scale": 5}),
        ("2 out of 5 stars", {"value": 2, "scale": 5}),
        ("3/5", {"value": 3, "scale": 5}),
    ]


def test_french_rating_forms(fr: ProcessingContext) -> None:
    text = "5/5 étoiles, 1 étoile, 10 sur 10, 4,5/5"
    assert found(RatingExtractor().extract(text, fr), text) == [
        ("5/5 étoiles", {"value": 5, "scale": 5}),
        ("1 étoile", {"value": 1, "scale": 5}),
        ("10 sur 10", {"value": 10, "scale": 10}),
        ("4,5/5", {"value": 4.5, "scale": 5}),
    ]


def test_dates_are_not_ratings(en: ProcessingContext) -> None:
    assert RatingExtractor().extract("on 4/5/2026 for 4 people", en) == []


def test_stars_before_scale(en: ProcessingContext, fr: ProcessingContext) -> None:
    text_fr = "je mets 3 étoiles sur 5"
    assert found(RatingExtractor().extract(text_fr, fr), text_fr) == [
        ("3 étoiles sur 5", {"value": 3, "scale": 5})
    ]
    text_en = "4 stars out of 5"
    assert found(RatingExtractor().extract(text_en, en), text_en) == [
        ("4 stars out of 5", {"value": 4, "scale": 5})
    ]


# --- review fixes: false positives and glued labels ---


def test_dates_and_fractions_are_not_ratings(en: ProcessingContext, fr: ProcessingContext) -> None:
    for text in [
        "need a table for four on 15/12 at 7 pm",
        "open 24/7",
        "in 1/2 hour",
        "50/50 split",
        "at 7/8 pm",
        "table 4/6",
        "2/3 people",
        "3/52",
    ]:
        assert RatingExtractor().extract(text, en) == [], text
    assert RatingExtractor().extract("pour 2/3 personnes", fr) == []


def test_years_times_and_phones_are_not_cued_references(
    en: ProcessingContext, fr: ProcessingContext
) -> None:
    for text, ctx in [
        ("réservation 2026", fr),
        ("réservation pour décembre 2026", fr),
        ("my booking for 2026 dinner", en),
        ("booking at 1930", en),
        ("booking for 1200 guests", en),
        ("numéro de téléphone 0612345678", fr),
        ("Ma réservation: 0612345678", fr),
    ]:
        assert ReferenceExtractor().extract(text, ctx) == [], text


def test_cued_reference_with_fillers_still_found(
    en: ProcessingContext, fr: ProcessingContext
) -> None:
    for text, ctx in [
        ("confirmation number: 482913", en),
        ("booking #48291", en),
        ("réservation n° 55123", fr),
        ("dossier numéro 77120", fr),
    ]:
        (e,) = ReferenceExtractor().extract(text, ctx)
        assert e.metadata["form"] == "cued", text


def test_phones_glued_to_labels(en: ProcessingContext, fr: ProcessingContext) -> None:
    assert [e.value for e in PhoneExtractor().extract("tel:0612345678", en)] == ["+212612345678"]
    text = "Tél.06 12 34 56 78"
    (e,) = PhoneExtractor().extract(text, fr)
    assert text[e.start : e.end] == "06 12 34 56 78" and e.value == "+212612345678"
    assert [e.value for e in PhoneExtractor().extract("WhatsApp+212612345678", en)] == [
        "+212612345678"
    ]
    two = PhoneExtractor().extract("0612345678/0698765432", fr)
    assert [e.value for e in two] == ["+212612345678", "+212698765432"]
