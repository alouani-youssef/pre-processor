from collections.abc import Mapping

from app.core.contracts import Entity, LanguageCode, ProcessingContext
from app.extraction.dictionary import StatusDictionary

ALIASES: Mapping[LanguageCode, Mapping[str, str]] = {
    "en": {"approved": "confirmed", "waitlist": "waitlisted", "pending": "pending"},
    "fr": {
        "en attente": "pending",
        "liste d'attente": "waitlisted",
        "confirmée": "confirmed",
        "installé à table": "seated",
    },
}
ALLOWED = ["confirmed", "pending", "waitlisted", "cancelled", "seated"]


def run(text: str, ctx: ProcessingContext) -> list[tuple[str, str, str]]:
    entities: list[Entity] = StatusDictionary(ALIASES, ALLOWED).extract(text, ctx)
    return [(text[e.start : e.end], e.value, e.metadata["match"]) for e in entities]


def test_exact_alias_and_canonical(en: ProcessingContext) -> None:
    assert run("It was approved, then cancelled.", en) == [
        ("approved", "confirmed", "exact"),
        ("cancelled", "cancelled", "exact"),
    ]


def test_case_insensitive_exact(en: ProcessingContext) -> None:
    assert run("Status: PENDING", en) == [("PENDING", "pending", "exact")]


def test_multi_word_french(fr: ProcessingContext) -> None:
    assert run("Elle est en attente, puis installé à table", fr) == [
        ("en attente", "pending", "exact"),
        ("installé à table", "seated", "exact"),
    ]


def test_curly_apostrophe(fr: ProcessingContext) -> None:
    assert run("sur la liste d’attente", fr) == [("liste d’attente", "waitlisted", "exact")]


def test_accentless_is_normalized(fr: ProcessingContext) -> None:
    assert run("elle est confirmee", fr) == [("confirmee", "confirmed", "normalized")]


def test_typo_is_fuzzy(en: ProcessingContext) -> None:
    ((surface, value, match),) = run("is it confirmd?", en)
    assert (surface, value, match) == ("confirmd", "confirmed", "fuzzy")


def test_fuzzy_needs_same_first_letter(en: ProcessingContext) -> None:
    assert run("we are spending a lot", en) == []


def test_language_scoped(en: ProcessingContext) -> None:
    assert run("en attente", en) == []


def test_longest_match_wins_without_overlap(fr: ProcessingContext) -> None:
    assert [s for s, _, _ in run("liste d'attente", fr)] == ["liste d'attente"]


def test_metadata(en: ProcessingContext) -> None:
    (e,) = StatusDictionary(ALIASES, ALLOWED).extract("approved", en)
    assert (e.type, e.extractor, e.metadata["surface"]) == (
        "status",
        "dictionary.status",
        "approved",
    )


FULL_FR: Mapping[LanguageCode, Mapping[str, str]] = {
    "fr": {
        "annulé": "cancelled",
        "confirmée": "confirmed",
        "acceptée": "confirmed",
        "validée": "confirmed",
        "valide": "confirmed",
        "approuvée": "confirmed",
    },
    "en": {"approved": "confirmed", "seated": "seated"},
}


def test_french_verbs_are_not_statuses(fr: ProcessingContext) -> None:
    for text in [
        "Je voudrais annuler ma réservation",
        "Pouvez-vous confirmer ma réservation ?",
        "Acceptez-vous les animaux ?",
        "merci de valider",
        "si on annule, on paie ?",
    ]:
        assert StatusDictionary(FULL_FR, ALLOWED).extract(text, fr) == [], text


def test_english_inflections_are_not_fuzzy_statuses(en: ProcessingContext) -> None:
    for text in ["please approve it", "we sweated a lot"]:
        assert StatusDictionary(FULL_FR, ALLOWED).extract(text, en) == [], text
