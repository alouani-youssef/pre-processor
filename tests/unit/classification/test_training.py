import json
from pathlib import Path
from typing import Any

import pytest

from app.classification.training import build_sets, evaluate_intents, main
from app.use_cases.loader import load_use_case

ROOT = Path(__file__).resolve().parents[3]
USE_CASE = load_use_case(ROOT / "uses_cases/reservation_management/def.yaml")


def ds(examples: list[dict[str, Any]]) -> dict[str, Any]:
    return {"dataset": {"examples": examples}}


def test_build_sets_maps_topics_to_groups_and_ratings() -> None:
    sets = build_sets(
        ds(
            [
                {
                    "id": "1",
                    "intent": "policy.inquiry",
                    "text": "corkage?",
                    "entities": [{"type": "policy_topic", "value": "corkage_fee"}],
                },
                {
                    "id": "2",
                    "intent": "feedback.submit",
                    "text": "great 5/5",
                    "entities": [{"type": "feedback_rating", "value": "5", "normalized": "5"}],
                },
                {"id": "3", "intent": "none", "text": "hi", "entities": []},
            ]
        ),
        USE_CASE,
    )
    assert sets["intent"] == (
        ["corkage?", "great 5/5", "hi"],
        ["policy.inquiry", "feedback.submit", "none"],
    )
    assert sets["policy_topic"] == (["corkage?"], ["outside_items"])
    assert sets["feedback_rating"] == (["great 5/5"], ["5"])


def test_evaluate_intents_with_threshold() -> None:
    gold = ["a", "a", "b", "none", "none"]
    # (best intent, probability) per message; threshold 0.5
    best = [("a", 0.9), ("b", 0.6), ("b", 0.4), ("none", 0.8), ("a", 0.7)]
    m = evaluate_intents(gold, best, threshold=0.5)
    assert m["argmax"]["accuracy"] == pytest.approx(3 / 5)
    # with the threshold, message 3 (b at 0.4) becomes none
    assert m["thresholded"]["accuracy"] == pytest.approx(2 / 5)
    assert m["none_rejection"] == pytest.approx(1 / 2)  # out-of-scope rejected
    assert m["false_rejection"] == pytest.approx(1 / 3)  # in-scope wrongly rejected
    assert set(m["per_intent"]["a"]) == {"precision", "recall", "support"}
    sweep = {row["threshold"]: row for row in m["sweep"]}
    assert set(sweep) == {0.2, 0.3, 0.4, 0.5, 0.6}
    assert sweep[0.5]["false_rejection"] == pytest.approx(1 / 3)
    assert sweep[0.2]["false_rejection"] == pytest.approx(0.0)


def test_cli_trains_both_languages(tmp_path: Path, capsys: Any) -> None:
    assert main(["--out", str(tmp_path)]) == 0
    for lang in ("en", "fr"):
        for task in ("intent", "policy_topic", "feedback_rating"):
            assert (tmp_path / lang / f"{task}.joblib").is_file()
        metrics = json.loads((tmp_path / lang / "metrics.json").read_text())
        assert metrics["intent"]["argmax"]["macro_f1"] > 0.8
        assert metrics["intent"]["base_sentences"]["examples"] < metrics["intent"]["eval_examples"]
        rating = metrics["feedback_rating"]
        assert rating["hybrid"]["accuracy"] > 0.95  # the written rating wins (Phase 1.5 design)
        assert rating["hybrid"]["explicit"] == rating["eval_examples"]
        assert "accuracy" in rating  # the classifier alone, reported for the no-number fallback
        assert {"policy_topic", "feedback_rating", "dataset_versions"} <= set(metrics)
    out = capsys.readouterr().out
    assert "macro F1" in out and "out-of-scope rejected" in out


def test_policy_topic_one_row_per_message_with_all_gold_groups() -> None:
    sets = build_sets(
        ds(
            [
                {
                    "id": "1",
                    "intent": "policy.inquiry",
                    "text": "pets and corkage?",
                    "entities": [
                        {"type": "policy_topic", "value": "pet_policy"},
                        {"type": "policy_topic", "value": "corkage_fee"},
                        {"type": "policy_topic", "value": "pet_policy"},
                    ],
                },
            ]
        ),
        USE_CASE,
    )
    assert sets["policy_topic"] == (["pets and corkage?"], ["animals"])  # first topic's group
    assert sets["policy_topic_gold"] == (["pets and corkage?"], ["animals|outside_items"])


def test_label_scores_count_any_gold_group() -> None:
    from app.classification.training import evaluate_labels

    m = evaluate_labels(
        ["animals|outside_items", "dietary"],
        ["outside_items", "animals"],
        classes=["animals", "dietary", "outside_items"],
    )
    assert m["accuracy"] == pytest.approx(0.5)  # any match counts; second is wrong
    assert m["classes"] == 3


def test_base_sentences_are_scored_separately() -> None:
    from app.classification.training import is_base

    texts = [
        "Did my table request go through?",
        "checking in: Did my table request go through?",
        "hello",
    ]
    assert is_base(texts) == [True, False, True]


def test_task_with_one_class_is_skipped(tmp_path: Path) -> None:
    from app.classification.training import train_language

    train = ds(
        [
            {"id": f"c{i}", "intent": "reservation.create", "text": f"book a table {i}"}
            for i in range(3)
        ]
        + [{"id": f"n{i}", "intent": "none", "text": f"hello {i}"} for i in range(3)]
    )
    metrics = train_language(train, train, USE_CASE, tmp_path)
    assert metrics["feedback_rating"] == {"skipped": "fewer than 2 classes in training"}
    assert (tmp_path / "intent.joblib").is_file() and not (
        tmp_path / "feedback_rating.joblib"
    ).exists()
