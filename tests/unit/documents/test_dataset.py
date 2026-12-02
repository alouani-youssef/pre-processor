from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.documents import (
    DocDataset,
    DocEntity,
    DocExample,
    DocSegment,
    dump_document_dataset,
    load_document_dataset,
    split_issues,
)

TEXT = "Requirements\n * Rust and Go"


def _example(id: str = "1", **over: Any) -> DocExample:
    data: dict[str, Any] = {
        "id": id,
        "title": "Rust Engineer",
        "text": TEXT,
        "intent": "job.posting",
        "labels": {"seniority": "senior"},
        "segments": [
            DocSegment(start=0, end=12, label="req_must"),
            DocSegment(start=16, end=27, label="req_must"),
        ],
        "entities": [
            DocEntity(type="skills", start=16, end=20, value="Rust", normalized="rust"),
        ],
        "expected": {"roleKind": "backend_engineer"},
    }
    data.update(over)
    return DocExample(**data)


def _dataset(*examples: DocExample) -> DocDataset:
    return DocDataset(
        name="job_description_train",
        version="1.0",
        language="en",
        kind="document",
        domain="job_description",
        examples=list(examples) or [_example()],
    )


def test_round_trip(tmp_path: Path) -> None:
    ds = _dataset()
    path = tmp_path / "en" / "train.yaml"
    dump_document_dataset(ds, path)
    assert load_document_dataset(path) == ds


def test_entity_value_must_match_its_field() -> None:
    with pytest.raises(ValidationError, match="does not match"):
        _example(entities=[DocEntity(type="skills", start=16, end=20, value="Java")])


def test_title_entity_checks_title() -> None:
    ex = _example(
        entities=[DocEntity(type="skills", field="title", start=0, end=4, value="Rust")]
    )
    assert ex.entities[0].field == "title"


def test_segments_must_be_sorted_and_disjoint() -> None:
    with pytest.raises(ValidationError, match="overlap"):
        _example(
            segments=[
                DocSegment(start=0, end=10, label="about"),
                DocSegment(start=5, end=12, label="about"),
            ]
        )


def test_segment_out_of_bounds() -> None:
    with pytest.raises(ValidationError):
        _example(segments=[DocSegment(start=0, end=len(TEXT) + 1, label="about")])


def test_duplicate_example_ids() -> None:
    with pytest.raises(ValidationError, match="duplicate"):
        _dataset(_example("1"), _example("1"))


def test_split_issues_reports_shared_ids() -> None:
    train = _dataset(_example("1"), _example("2"))
    eval_ = _dataset(_example("2"), _example("3"))
    assert split_issues(train, eval_) == ["example 2 is in both train and eval"]
