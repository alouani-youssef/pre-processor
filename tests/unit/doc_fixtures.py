"""A small synthetic document use case and dataset for trainer and engine tests."""

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent / "classification"))

from fake_encoder import FakeEncoder  # noqa: E402

from app.core.contracts import UseCase  # noqa: E402
from app.documents import DocDataset, DocExample  # noqa: E402
from app.documents.dataset import DocLabel  # noqa: E402

__all__ = ["FakeEncoder", "RecordingEncoder", "USE_CASE", "dataset", "use_case", "write_use_case"]

USE_CASE: dict[str, Any] = {
    "name": "doc_case",
    "version": 1,
    "languages": ["en"],
    "intents": [{"name": "doc.item"}],
    "entities": [{"name": "thing", "type": "text"}],
    "segments": {"labels": ["head", "body"]},
    "labels": [
        {"name": "color", "allowed_values": ["red", "blue"], "applies_to": ["doc.item"]},
        {
            "name": "size",
            "allowed_values": ["small", "large", "unstated"],
            "applies_to": ["doc.item"],
            "unstated": "unstated",
        },
    ],
    "slots": {
        "doc.item": [
            {"name": "color", "accepted_labels": ["color"]},
            {"name": "size", "accepted_labels": ["size"]},
            {"name": "thing", "accepted_entities": ["thing"]},
        ]
    },
}

_COLOR_WORDS = {"red": "cherry tomato ruby crimson", "blue": "ocean sky sapphire navy"}
_SIZE_WORDS = {"small": "tiny little mini", "large": "huge giant big", "unstated": "plain"}


def use_case(**over: Any) -> UseCase:
    return UseCase.model_validate({**USE_CASE, **over})


def example(i: int, color: str, size: str, intent: str = "doc.item") -> DocExample:
    text = f"item {i}\n{_COLOR_WORDS[color]}\n{_SIZE_WORDS[size]}"
    return DocExample(
        id=str(i),
        text=text,
        intent=intent,
        entities=[
            DocLabel(type="color", value=color, normalized=color),
            DocLabel(type="size", value=size, normalized=size),
        ],
    )


def dataset(n: int = 40, start: int = 0, name: str = "doc_train") -> DocDataset:
    colors, sizes = ["red", "blue"], ["small", "large", "unstated"]
    examples = [example(start + i, colors[i % 2], sizes[i % 3]) for i in range(n)]
    return DocDataset(
        name=name,
        version="1.0",
        language="en",
        kind="document",
        domain="doc",
        entity_schema={"name": "doc_case", "version": 1},
        reference_date="2026-12-04",
        reference_timezone="Africa/Casablanca",
        reference_time="2026-12-04T08:00:00Z",
        examples=examples,
    )


class RecordingEncoder(FakeEncoder):
    """Records every text it embeds, to check that nothing is embedded twice."""

    def __init__(self) -> None:
        super().__init__()
        self.texts: list[str] = []

    def encode(self, texts: Any) -> Any:
        self.texts.extend(texts)
        return super().encode(texts)


def write_use_case(use_cases_dir: Path) -> Path:
    """Write the synthetic use case (def.yaml, en train/eval) under `use_cases_dir`."""
    import yaml

    from app.documents import dump_document_dataset

    root = use_cases_dir / USE_CASE["name"]
    root.mkdir(parents=True, exist_ok=True)
    (root / "def.yaml").write_text(yaml.safe_dump(USE_CASE, sort_keys=False))
    dump_document_dataset(dataset(), root / "en" / "train.yaml")
    dump_document_dataset(dataset(12, start=100, name="doc_eval"), root / "en" / "eval.yaml")
    return root / "def.yaml"
