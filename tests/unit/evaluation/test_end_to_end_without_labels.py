"""End-to-end evaluation of a use case that has no label classifiers.

Regression: evaluation loaded `policy_topic.joblib` and `feedback_rating.joblib`
unconditionally, so every use case without those reservation labels (complaint
management, job extraction…) failed evaluation and never got an `evaluation.json`.
"""

from pathlib import Path
from typing import Any

import pytest
import yaml

from app.classification.model import TextClassifier
from app.core.contracts import Entity, ProcessingContext
from app.evaluation.end_to_end import evaluate_all
from app.slots import SlotExample, SlotTagger
from app.use_cases.loader import load_use_case

DEFINITION = {
    "name": "complaints",
    "version": 1,
    "languages": ["en"],
    "intents": [{"name": "complaint.submit", "description": "Report a complaint"}],
    "entities": [{"name": "location", "type": "text", "description": "Where it happened"}],
    "slots": {"complaint.submit": [{"name": "location", "accepted_entities": ["location"]}]},
}
PLACES = ["lobby", "pool", "restaurant", "gym", "bar"]
COMPLAINTS = [f"The {place} was dirty and nobody cleaned it" for place in PLACES]
OTHERS = ["What time is breakfast?", "Thank you for a lovely stay", "Is the pool open?"]


def _span(text: str, piece: str) -> dict[str, Any]:
    start = text.index(piece)
    return {"type": "location", "value": piece, "start": start, "end": start + len(piece)}


@pytest.fixture(scope="module")
def setup(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root = tmp_path_factory.mktemp("e2e")
    use_case_dir = root / "uses_cases" / "complaints"
    (use_case_dir / "en").mkdir(parents=True)
    (use_case_dir / "def.yaml").write_text(yaml.safe_dump(DEFINITION), encoding="utf-8")
    examples = [
        {"id": f"C{i}", "intent": "complaint.submit", "text": t, "entities": [_span(t, p)]}
        for i, (t, p) in enumerate(zip(COMPLAINTS, PLACES, strict=True))
    ] + [{"id": f"N{i}", "intent": "none", "text": t} for i, t in enumerate(OTHERS)]
    eval_path = use_case_dir / "en" / "eval.yaml"
    eval_path.write_text(
        yaml.safe_dump(
            {
                "dataset": {
                    "name": "complaints_eval",
                    "version": "1.0",
                    "language": "en",
                    "reference_time": "2026-12-02T12:00:00+00:00",
                    "reference_timezone": "UTC",
                    "examples": examples,
                }
            }
        ),
        encoding="utf-8",
    )

    # Only the intent classifier and the slot tagger: no policy_topic / feedback_rating.
    version_dir = root / "artifacts" / "complaints" / "v1"
    TextClassifier().fit(
        [*COMPLAINTS, *OTHERS], ["complaint.submit"] * len(COMPLAINTS) + ["none"] * len(OTHERS)
    ).save(version_dir / "classifiers" / "en" / "intent.joblib")
    train = [
        SlotExample(text=t, entities=[], spans=[(t.index(p), t.index(p) + len(p), "location")])
        for t, p in zip(COMPLAINTS, PLACES, strict=True)
    ]
    (version_dir / "slots" / "en").mkdir(parents=True)
    SlotTagger.train("en", train, dev=[], epochs=3).save(version_dir / "slots" / "en" / "model")
    return {
        "use_case": load_use_case(use_case_dir / "def.yaml"),
        "artifacts": root / "artifacts",
        "eval_path": eval_path,
        "examples": len(examples),
    }


def _no_entities(text: str, ctx: ProcessingContext) -> list[Entity]:
    return []


def test_evaluates_use_case_without_label_classifiers(setup: dict[str, Any]) -> None:
    report = evaluate_all(
        use_case=setup["use_case"],
        artifacts_dir=setup["artifacts"],
        version="v1",
        eval_paths={"en": setup["eval_path"]},
        extract_fn=_no_entities,
    )

    en = report["languages"]["en"]
    assert en["examples"] == setup["examples"]  # was len(<yaml mapping>) == 1
    assert en["labels"] == {}
    assert en["intent"]["per_intent"].keys() == {"complaint.submit", "none"}
    assert "location" in en["slots_span"]["per_slot"]
    assert set(report["recommended_thresholds"]) == {"language", "intent", "slot"}
