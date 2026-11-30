from pathlib import Path

import pytest

from app.classification import IntentClassifier, TextClassifier, prepare

TEXTS = [
    "book a table for 4 tomorrow",
    "reserve a table for two tonight",
    "I want to book for 6 people",
    "can I get a table for 3 on Friday",
    "table for 2 at 8 pm please",
    "cancel my booking REF-33291",
    "please cancel reservation BK-2026-1042",
    "cancel my table tonight",
    "I need to cancel my reservation",
    "cancel booking ref 12345",
    "hello",
    "what's the weather",
    "tell me a joke",
    "good morning",
    "who won the game",
]
LABELS = ["reservation.create"] * 5 + ["reservation.cancel"] * 5 + ["none"] * 5


@pytest.fixture(scope="module")
def model() -> TextClassifier:
    return TextClassifier().fit(TEXTS, LABELS)


def test_prepare_lowercases_normalizes_and_masks_digits() -> None:
    assert prepare("Cancel  REF-33291 for 4 People’s table") == "cancel ref-0 for 0 people's table"


def test_predict_proba_sorted_and_sums_to_one(model: TextClassifier) -> None:
    ranked = model.predict_proba("please cancel my booking REF-55912")
    assert ranked[0][0] == "reservation.cancel"
    assert [p for _, p in ranked] == sorted((p for _, p in ranked), reverse=True)
    assert abs(sum(p for _, p in ranked) - 1) < 1e-6


def test_deterministic(model: TextClassifier) -> None:
    again = TextClassifier().fit(TEXTS, LABELS)
    assert again.predict_proba("table for 5 on Sunday") == model.predict_proba(
        "table for 5 on Sunday"
    )


def test_save_and_load(model: TextClassifier, tmp_path: Path) -> None:
    path = tmp_path / "m.joblib"
    model.save(path)
    loaded = TextClassifier.load(path)
    assert loaded.predict_proba("cancel it") == model.predict_proba("cancel it")
    assert loaded.labels == ["none", "reservation.cancel", "reservation.create"]


def test_fit_needs_two_classes() -> None:
    with pytest.raises(ValueError, match="at least two"):
        TextClassifier().fit(["a", "b"], ["x", "x"])


def test_intent_prediction_and_none(model: TextClassifier) -> None:
    clf = IntentClassifier(model, threshold=0.5)
    p = clf.predict("can I book a table for 4 people on Saturday")
    assert p.intent is not None and p.intent.name == "reservation.create"
    assert len(p.candidates) == 3
    assert clf.predict("tell me a funny joke").intent is None  # best is `none`


def test_low_confidence_is_unknown(model: TextClassifier) -> None:
    clf = IntentClassifier(model, threshold=0.99)
    p = clf.predict("can I book a table")
    assert p.intent is None and p.candidates[0].name == "reservation.create"


def test_top_k(model: TextClassifier) -> None:
    assert len(IntentClassifier(model, threshold=0.5, top_k=2).predict("hi").candidates) == 2


def test_regularization_is_fixed_at_ten() -> None:
    """C=10: probabilities sharp enough for a threshold; C was not tuned on the eval set."""
    assert TextClassifier()._pipeline.get_params()["model__C"] == 10


def test_rating_classifier_keeps_digits() -> None:
    """A rating model must see "4/5"; masking digits left it with sentiment words only."""
    assert prepare("Great dinner, 4/5", mask_digits=False) == "great dinner, 4/5"
    texts = ["lovely 5/5", "great 5/5", "fine 3/5", "ok 3/5", "awful 1/5", "bad 1/5"]
    model = TextClassifier(mask_digits=False).fit(texts, ["5", "5", "3", "3", "1", "1"])
    assert model.predict_proba("superb 5/5")[0][0] == "5"
    assert model.predict_proba("poor 1/5")[0][0] == "1"
