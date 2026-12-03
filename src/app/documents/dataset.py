"""Document datasets: long texts with document labels, labelled segments and entity spans.

Same top level as the message datasets (`{"dataset": {header…, "examples": […]}}`), with
`kind: document`. Offsets are code-point indices into the entity's field (`title` or `text`).
"""

from collections import Counter
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import Field, model_validator

from app.core.contracts import LanguageCode
from app.core.contracts._base import FrozenModel


class DocSegment(FrozenModel):
    start: int = Field(ge=0)
    end: int
    label: str
    source: Literal["auto", "reviewed"] = "auto"


class DocEntity(FrozenModel):
    type: str
    field: Literal["title", "text"] = "text"
    start: int = Field(ge=0)
    end: int
    value: str
    normalized: Any = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class DocLabel(FrozenModel):
    """A message-level label in the same annotation list as span entities."""

    type: str
    value: str
    normalized: Any = None


class DocExample(FrozenModel):
    id: str
    title: str | None = None
    text: str
    intent: str
    labels: dict[str, str] = Field(default_factory=dict)
    segments: list[DocSegment] = Field(default_factory=list)
    entities: list[DocEntity | DocLabel] = Field(default_factory=list)
    expected: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_offsets(self) -> Self:
        previous_end = 0
        for s in self.segments:
            if not s.start < s.end <= len(self.text):
                raise ValueError(f"{self.id}: segment {s.start}-{s.end} is out of bounds")
            if s.start < previous_end:
                raise ValueError(f"{self.id}: segment {s.start}-{s.end} overlaps the previous one")
            previous_end = s.end
        for e in self.entities:
            if isinstance(e, DocLabel):
                continue
            if e.field == "title" and self.title is None:
                raise ValueError(f"{self.id}: title entity {e.value!r} has no title field")
            source = self.title if e.field == "title" else self.text
            assert source is not None
            if not e.start < e.end <= len(source) or source[e.start : e.end] != e.value:
                raise ValueError(
                    f"{self.id}: entity {e.value!r} does not match {e.field}[{e.start}:{e.end}]"
                )
        return self


class DocDataset(FrozenModel):
    name: str
    version: str
    language: LanguageCode
    kind: Literal["document"]
    domain: str
    entity_schema: dict[str, Any] | None = None
    reference_date: str | None = None
    reference_timezone: str | None = None
    reference_time: str | None = None
    examples: list[DocExample]

    @model_validator(mode="after")
    def _check_ids(self) -> Self:
        for id_, n in Counter(e.id for e in self.examples).items():
            if n > 1:
                raise ValueError(f"duplicate example id: {id_}")
        return self


def load_document_dataset(path: Path) -> DocDataset:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return DocDataset.model_validate(raw["dataset"])


def dump_document_dataset(ds: DocDataset, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(
        {"dataset": ds.model_dump(mode="json")},
        sort_keys=False,
        allow_unicode=True,
        width=100,
    )
    path.write_text(text, encoding="utf-8")


def split_issues(train: DocDataset, eval_: DocDataset) -> list[str]:
    shared = {e.id for e in train.examples} & {e.id for e in eval_.examples}
    return [f"example {id_} is in both train and eval" for id_ in sorted(shared)]
