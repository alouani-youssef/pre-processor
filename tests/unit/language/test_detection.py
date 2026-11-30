from pathlib import Path

import pytest

from app.language.detection import FastTextDetector, mask_for_detection


@pytest.fixture(scope="module")
def detector(fasttext_model_path: Path) -> FastTextDetector:
    return FastTextDetector(fasttext_model_path)


def test_mask_drops_digits_and_emails() -> None:
    masked = mask_for_detection("Book REF-33291 at 8:30 for john@x.com please")
    assert masked == "Book at for please"


def test_mask_flattens_newlines() -> None:
    assert mask_for_detection("Bonjour,\n une  table\tpour") == "Bonjour, une table pour"


def test_detects_english(detector: FastTextDetector) -> None:
    d = detector.detect("I would like to book a table for four")
    assert d.status == "detected" and d.language == "en"
    assert d.confidence is not None and d.confidence >= 0.8


def test_detects_french(detector: FastTextDetector) -> None:
    d = detector.detect("Je voudrais réserver une table")
    assert (d.status, d.language) == ("detected", "fr")


def test_short_french_is_detected(detector: FastTextDetector) -> None:
    d = detector.detect("merci")
    assert (d.status, d.language) == ("detected", "fr")


def test_references_do_not_hurt(detector: FastTextDetector) -> None:
    d = detector.detect("Checking in for our table tonight at 8 PM, booking REF-33291")
    assert (d.status, d.language) == ("detected", "en")


def test_other_language_is_unsupported(detector: FastTextDetector) -> None:
    d = detector.detect("Hola, quiero una mesa para dos")
    assert d.status == "unsupported" and d.language is None
    assert d.candidates[0].code == "es"


@pytest.mark.parametrize("text", ["REF-33291", "4", "john@x.com 8:30"])
def test_masked_empty_is_uncertain(detector: FastTextDetector, text: str) -> None:
    d = detector.detect(text)
    assert d.status == "uncertain" and d.language is None and d.candidates == []


def test_newlines_are_handled(detector: FastTextDetector) -> None:
    d = detector.detect("Bonjour,\nune table pour deux")
    assert (d.status, d.language) == ("detected", "fr")


@pytest.mark.parametrize("text", ["👍", "??", "..."])
def test_no_words_is_not_detected(detector: FastTextDetector, text: str) -> None:
    assert detector.detect(text).status != "detected"


def test_missing_model_file(tmp_path: Path) -> None:
    missing = tmp_path / "nope.ftz"
    with pytest.raises(FileNotFoundError, match="nope.ftz"):
        FastTextDetector(missing)


def test_candidates_are_raw_top_k(detector: FastTextDetector) -> None:
    d = detector.detect("Je voudrais réserver une table")
    assert len(d.candidates) == 5
    scores = [c.confidence or 0.0 for c in d.candidates]
    assert scores == sorted(scores, reverse=True)
    assert not any(c.code.startswith("__label__") for c in d.candidates)


def test_text_is_not_mutated(detector: FastTextDetector) -> None:
    text = "Book REF-1 at 8:30\nplease"
    detector.detect(text)
    assert text == "Book REF-1 at 8:30\nplease"


@pytest.mark.parametrize("text", ["salut"])
def test_weak_guess_of_another_language_is_uncertain(detector: FastTextDetector, text: str) -> None:
    """FastText guesses Italian/Portuguese at low confidence: that is not evidence of another
    language, so the answer is `uncertain`, not `unsupported`."""
    d = detector.detect(text)
    assert d.status == "uncertain" and d.language is None
    assert d.candidates and d.candidates[0].code not in ("en", "fr")


def test_confident_other_language_is_still_unsupported(detector: FastTextDetector) -> None:
    d = detector.detect("Ich möchte einen Tisch für zwei Personen reservieren")
    assert d.status == "unsupported" and d.candidates[0].code == "de"
