import json
from collections import Counter
from pathlib import Path

import pytest
from doc_fixtures import FakeEncoder, RecordingEncoder, dataset, example, use_case

from app.documents import DocDataset
from app.documents.training import train_language

LABEL_KEYS = {
    "train_examples",
    "eval_examples",
    "threshold",
    "precision",
    "coverage",
    "macro_f1",
    "support",
    "rules",
    "seconds",
    "accuracy",
    "recall",
}


def _eval() -> DocDataset:
    return dataset(12, start=100, name="doc_eval")


def test_train_language_writes_labels_and_metrics(tmp_path: Path) -> None:
    out = tmp_path / "out"
    metrics = train_language(dataset(), _eval(), use_case(), tmp_path, FakeEncoder(), out)
    assert (tmp_path / "out" / "labels" / "color.joblib").is_file()
    assert (tmp_path / "out" / "labels" / "size.joblib").is_file()
    assert set(metrics["labels"]["color"]) == LABEL_KEYS
    assert metrics["intent"] == {"fixed": "doc.item"}
    assert metrics["encoder"] == "fake@0+pool200"
    assert not (tmp_path / "out" / "intent.joblib").exists()


def test_separable_label_is_emitted_precisely(tmp_path: Path) -> None:
    m = train_language(dataset(), _eval(), use_case(), tmp_path, FakeEncoder(), tmp_path / "o")
    color = m["labels"]["color"]
    assert color["threshold"] is not None
    assert color["coverage"] > 0.5
    assert color["precision"] >= 0.9
    assert color["support"] == {"red": 6, "blue": 6}


def test_rare_class_does_not_crash(tmp_path: Path) -> None:
    examples = [example(i, "red" if i % 2 else "blue", "small" if i % 2 else "unstated")
                for i in range(40)]
    examples.append(example(999, "red", "large"))  # the only `large`
    train = dataset().model_copy(update={"examples": examples})
    m = train_language(train, _eval(), use_case(), tmp_path, FakeEncoder(), tmp_path / "o")
    assert "threshold" in m["labels"]["size"]
    assert m["labels"]["size"]["train_examples"] == 41


def test_unreachable_target_abstains(tmp_path: Path) -> None:
    ds = dataset()
    same = [e.model_copy(update={"text": "same text"}) for e in ds.examples]
    ds = ds.model_copy(update={"examples": same})
    m = train_language(ds, _eval(), use_case(), tmp_path, FakeEncoder(), tmp_path / "o")
    assert m["labels"]["color"]["threshold"] is None
    assert m["labels"]["color"]["coverage"] == 0.0
    assert m["labels"]["color"]["precision"] is None


def test_single_value_label_is_skipped(tmp_path: Path) -> None:
    ds = dataset()
    reds = [example(i, "red", "small") for i in range(10)]
    ds = ds.model_copy(update={"examples": reds})
    m = train_language(ds, _eval(), use_case(), tmp_path, FakeEncoder(), tmp_path / "o")
    assert m["labels"]["color"] == {"skipped": "fewer than 2 classes"}


def test_two_intents_train_an_intent_model(tmp_path: Path) -> None:
    uc = use_case(intents=[{"name": "doc.item"}, {"name": "doc.other"}])
    ds = dataset()
    mixed = [
        example(i, "red" if i % 2 else "blue", "small", "doc.item" if i % 2 else "doc.other")
        for i in range(40)
    ]
    ds = ds.model_copy(update={"examples": mixed})
    m = train_language(ds, _eval(), uc, tmp_path, FakeEncoder(), tmp_path / "o")
    assert (tmp_path / "o" / "intent.joblib").is_file()
    assert "fixed" not in m["intent"]


def test_encoder_embeds_each_text_once(tmp_path: Path) -> None:
    enc = RecordingEncoder()
    train_language(dataset(), _eval(), use_case(), tmp_path, enc, tmp_path / "o")
    repeated = [t for t, n in Counter(enc.texts).items() if n > 1]
    assert repeated == []


def test_cli_writes_staged_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import yaml

    from app.documents import dump_document_dataset, training

    root = tmp_path / "uc"
    (root).mkdir()
    definition = use_case().model_dump(mode="json", exclude={"intents"})
    (root / "def.yaml").write_text(yaml.safe_dump(definition | {"intents": [{"name": "doc.item"}]}))
    dump_document_dataset(dataset(), root / "en" / "train.yaml")
    dump_document_dataset(_eval(), root / "en" / "eval.yaml")
    monkeypatch.setattr(training, "SentenceEncoder", lambda path: FakeEncoder())
    code = training.main(
        [
            "--use-case", str(root / "def.yaml"), "--root", str(root), "--language", "en",
            "--version", "v1", "--out", str(tmp_path / "artifacts"),
            "--encoders", json.dumps({"en": str(tmp_path / "enc")}),
        ]
    )
    assert code == 0
    lang_dir = tmp_path / "artifacts" / "doc_case" / "v1" / "classifiers" / "en"
    metrics = json.loads((lang_dir / "metrics.json").read_text())
    assert metrics["model_version"] == "v1"
    assert set(metrics["dataset_versions"]) == {"train", "eval"}
    assert (lang_dir / "labels" / "color.joblib").is_file()


def test_unstated_predictions_do_not_count_as_emitted(tmp_path: Path) -> None:
    ds = dataset()
    plain = [example(i, "red" if i % 2 else "blue", "unstated") for i in range(39)]
    plain.append(example(99, "red", "small"))
    ds = ds.model_copy(update={"examples": plain})
    ev = dataset(12, start=100).model_copy(
        update={"examples": [example(100 + i, "red", "unstated") for i in range(12)]}
    )
    m = train_language(ds, ev, use_case(), tmp_path, FakeEncoder(), tmp_path / "o")
    size = m["labels"]["size"]
    assert size["coverage"] == 0.0
    assert size["precision"] is None
    assert size["recall"] is None  # no stated gold value in eval


def test_document_texts_are_pooled(tmp_path: Path) -> None:
    m = train_language(dataset(), _eval(), use_case(), tmp_path, FakeEncoder(), tmp_path / "o")
    assert m["encoder"].startswith("fake@0+pool")
