"""Use-case ontology schema (spec §7.2): intents, span entities, labels and slots."""

import re
from collections import Counter
from collections.abc import Iterable
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from ._base import FrozenModel
from .constraints import (
    CONSTRAINT_MODELS,
    Constraints,
    EntityType,
    loosened_keys,
    parse_constraints,
)
from .entities import EntityRole
from .language import LanguageCode

ExtractorHint = Literal["duckling", "pattern", "dictionary", "ner"]

NONE_INTENT = "none"
_NONE_DEFINITION = {"name": NONE_INTENT, "description": "Out-of-scope message (built in)"}


class IntentDefinition(FrozenModel):
    name: str = Field(pattern=r"^([a-z_]+\.[a-z_]+|none)$")
    description: str | None = None


class EntityDefinition(FrozenModel):
    name: str
    kind: Literal["span"] = "span"
    type: EntityType
    description: str | None = None
    extractor_hint: ExtractorHint | None = None
    allowed_values: list[str] | None = None
    aliases: dict[LanguageCode, dict[str, str]] | None = None
    constraints: Constraints | None = None

    @model_validator(mode="before")
    @classmethod
    def _parse_constraints(cls, data: Any) -> Any:
        if isinstance(data, dict) and isinstance(data.get("constraints"), dict):
            entity_type = data.get("type")
            if entity_type in CONSTRAINT_MODELS:
                data = {**data, "constraints": parse_constraints(entity_type, data["constraints"])}
        return data

    @model_validator(mode="after")
    def _check_status(self) -> Self:
        if self.aliases is not None and self.type != "status":
            raise ValueError(f"entities.{self.name}: aliases are only allowed on status entities")
        if self.type == "status" and not self.allowed_values:
            raise ValueError(f"entities.{self.name}: status entities need allowed_values")
        allowed = set(self.allowed_values or [])
        for lang, table in (self.aliases or {}).items():
            for alias, target in table.items():
                if target not in allowed:
                    raise ValueError(
                        f"entities.{self.name}.aliases.{lang}: "
                        f"'{alias}' maps to unknown value '{target}'"
                    )
        return self


TEXT_FIELD = "text"  # the request text; always present, so never declared in input_fields
ABSTAINED_SEGMENT = "unknown"  # what a segment classifier returns below its threshold
_FIELD_NAME = r"^[a-z_]+$"


class SegmentsDefinition(FrozenModel):
    """Document use cases: how the text is split, and the label set of its segments."""

    splitter: Literal["lines"] = "lines"
    labels: list[str]

    @model_validator(mode="after")
    def _check_labels(self) -> Self:
        if len(self.labels) < 2:
            raise ValueError("segments.labels: needs at least 2 labels")
        for name in _duplicates(self.labels):
            raise ValueError(f"segments.labels: duplicate label '{name}'")
        if ABSTAINED_SEGMENT in self.labels:
            raise ValueError(
                f"segments.labels: '{ABSTAINED_SEGMENT}' is built in (the abstain value)"
            )
        for name in self.labels:
            if not re.fullmatch(_FIELD_NAME, name):
                raise ValueError(f"segments.labels: invalid label name '{name}'")
        return self


class LabelInput(FrozenModel):
    """What a document label is predicted from: `fields` joined by newlines, in order. With
    `segments`, the `text` field is replaced by the lines carrying one of those segment labels."""

    fields: list[str] = Field(default_factory=lambda: [TEXT_FIELD], min_length=1)
    segments: list[str] | None = None


class RulesRef(FrozenModel):
    """Keyword rules run before the classifier; `key` (default: the label name) selects the
    list in the file. Paths are relative to `def.yaml`."""

    file: str
    key: str | None = None


class DictionaryRef(FrozenModel):
    file: str


class LabelDefinition(FrozenModel):
    name: str
    description: str | None = None
    allowed_values: list[str] = Field(min_length=1)
    # Optional coarser classes the classifier predicts: group -> the values it contains.
    groups: dict[str, list[str]] | None = None
    # Intents the label is predicted for; empty means every intent except `none`.
    applies_to: list[str] = Field(default_factory=list)
    input: LabelInput | None = None
    rules: RulesRef | None = None
    # Value used when the classifier abstains or the gold label is missing; None = no value.
    unstated: str | None = None
    # Optional per-label precision target; overrides the global use_case.precision_target.
    precision_target: float | None = None

    @model_validator(mode="after")
    def _check_unstated(self) -> Self:
        if self.unstated is not None and self.unstated not in self.allowed_values:
            raise ValueError(
                f"labels.{self.name}.unstated: '{self.unstated}' is not an allowed value"
            )
        return self

    @model_validator(mode="after")
    def _check_precision_target(self) -> Self:
        if self.precision_target is not None and not (0 < self.precision_target <= 1):
            raise ValueError(
                f"labels.{self.name}.precision_target: must be between 0 and 1, got {self.precision_target}"
            )
        return self

    @model_validator(mode="after")
    def _check_groups(self) -> Self:
        if self.groups is None:
            return self
        seen: set[str] = set()
        allowed = set(self.allowed_values)
        for values in self.groups.values():
            for v in values:
                if v not in allowed:
                    raise ValueError(f"{self.name}: unknown value '{v}' in groups")
                if v in seen:
                    raise ValueError(f"{self.name}: '{v}' is in more than one group")
                seen.add(v)
        missing = [v for v in self.allowed_values if v not in seen]
        if missing:
            raise ValueError(f"{self.name}: values without a group: {', '.join(missing)}")
        return self

    def group_of(self, value: str) -> str | None:
        for group, values in (self.groups or {}).items():
            if value in values:
                return group
        return None

    @property
    def group_values(self) -> list[str]:
        return sorted(self.groups or {})


class SlotDefinition(FrozenModel):
    name: str
    accepted_entities: list[str] = Field(default_factory=list)
    accepted_labels: list[str] = Field(default_factory=list)
    required: bool = False
    accepts_roles: list[EntityRole] = Field(default_factory=list)
    constraints: dict[str, Any] = Field(default_factory=dict)
    default: Any = None


class Thresholds(FrozenModel):
    language: float = Field(default=0.80, ge=0, le=1)
    intent: float = Field(default=0.50, ge=0, le=1)
    slot: float = Field(default=0.50, ge=0, le=1)


def _duplicates(names: Iterable[str]) -> list[str]:
    return [name for name, count in Counter(names).items() if count > 1]


class UseCase(FrozenModel):
    name: str
    version: int = Field(ge=1)
    languages: list[LanguageCode] = Field(min_length=1)
    thresholds: Thresholds = Field(default_factory=Thresholds)
    intents: list[IntentDefinition]
    entities: list[EntityDefinition]
    labels: list[LabelDefinition] = Field(default_factory=list)
    slots: dict[str, list[SlotDefinition]] = Field(default_factory=dict)
    # Document use cases (spec: job description extraction, J2).
    input_fields: list[str] = Field(default_factory=list)
    segments: SegmentsDefinition | None = None
    dictionaries: dict[str, DictionaryRef] = Field(default_factory=dict)
    # Precision every calibrated document label must reach before it is emitted.
    precision_target: float = Field(default=0.90, gt=0, le=1)

    @property
    def is_document(self) -> bool:
        return self.segments is not None

    def label_input(self, name: str) -> LabelInput:
        label = next(lb for lb in self.labels if lb.name == name)
        return label.input or LabelInput()

    @model_validator(mode="before")
    @classmethod
    def _add_none_intent(cls, data: Any) -> Any:
        if not isinstance(data, dict) or not isinstance(data.get("intents"), list):
            return data
        declared = [
            i for i in data["intents"] if isinstance(i, dict) and i.get("name") == NONE_INTENT
        ]
        # A dumped UseCase carries the built-in entry verbatim; only a hand-written one is an error.
        if declared == [_NONE_DEFINITION] and data["intents"][-1] == _NONE_DEFINITION:
            return data
        if declared:
            raise ValueError(f"intents: '{NONE_INTENT}' is built in, do not declare it")
        return {**data, "intents": [*data["intents"], _NONE_DEFINITION]}

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        for kind, names in (
            ("intent", [i.name for i in self.intents]),
            ("entity", [e.name for e in self.entities]),
            ("label", [lb.name for lb in self.labels]),
        ):
            for name in _duplicates(names):
                raise ValueError(f"duplicate {kind} name: {name}")

        entities = {e.name: e for e in self.entities}
        label_names = {lb.name for lb in self.labels}
        for name in sorted(entities.keys() & label_names):
            raise ValueError(f"name used by both an entity and a label: {name}")

        intent_names = {i.name for i in self.intents}
        self._check_document(intent_names)
        for intent, slots in self.slots.items():
            if intent == NONE_INTENT:
                raise ValueError("slots.none: the none intent takes no slots")
            if intent not in intent_names:
                raise ValueError(f"slots.{intent}: unknown intent")
            for slot_name in _duplicates(s.name for s in slots):
                raise ValueError(f"slots.{intent}: duplicate slot '{slot_name}'")
            for slot in slots:
                where = f"slots.{intent}.{slot.name}"
                if not slot.accepted_entities and not slot.accepted_labels:
                    raise ValueError(f"{where}: accepts no entity or label")
                if slot.constraints and not slot.accepted_entities:
                    raise ValueError(f"{where}: constraints need an accepted entity")
                for entity in slot.accepted_entities:
                    if entity not in entities:
                        raise ValueError(f"{where}: unknown entity '{entity}'")
                for label in slot.accepted_labels:
                    if label not in label_names:
                        raise ValueError(f"{where}: unknown label '{label}'")
                for entity_name in slot.accepted_entities:
                    _check_slot_constraints(where, slot, entities[entity_name])
        return self

    def _check_document(self, intent_names: set[str]) -> None:
        for name in _duplicates(self.input_fields):
            raise ValueError(f"input_fields: duplicate field '{name}'")
        for name in self.input_fields:
            if name == TEXT_FIELD:
                raise ValueError(
                    f"input_fields: '{TEXT_FIELD}' is always present, do not declare it"
                )
            if not re.fullmatch(_FIELD_NAME, name):
                raise ValueError(f"input_fields: invalid field name '{name}'")
        fields = {TEXT_FIELD, *self.input_fields}
        segment_labels = set(self.segments.labels) if self.segments is not None else set()
        for label in self.labels:
            for intent in label.applies_to:
                if intent == NONE_INTENT or intent not in intent_names:
                    raise ValueError(f"labels.{label.name}.applies_to: unknown intent '{intent}'")
            if label.input is None:
                continue
            for name in label.input.fields:
                if name not in fields:
                    raise ValueError(f"labels.{label.name}.input: unknown input field '{name}'")
            for name in label.input.segments or []:
                if self.segments is None:
                    raise ValueError(
                        f"labels.{label.name}.input: segment '{name}' but the use case "
                        "declares no segments"
                    )
                if name not in segment_labels:
                    raise ValueError(f"labels.{label.name}.input: unknown segment '{name}'")

    def slots_for(self, intent: str) -> list[SlotDefinition]:
        return list(self.slots.get(intent, []))


def _check_slot_constraints(where: str, slot: SlotDefinition, entity: EntityDefinition) -> None:
    if not slot.constraints:
        return
    try:
        parsed = parse_constraints(entity.type, slot.constraints)
    except ValueError as exc:
        raise ValueError(f"{where}: {exc} (entity '{entity.name}')") from exc
    base = entity.constraints or CONSTRAINT_MODELS[entity.type]()
    for key in loosened_keys(base, parsed):
        raise ValueError(f"{where}: constraint '{key}' loosens entity '{entity.name}'")
