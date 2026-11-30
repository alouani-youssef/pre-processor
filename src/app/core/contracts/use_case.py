"""Use-case ontology schema (spec §7.2): intents, span entities, labels and slots."""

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


class LabelDefinition(FrozenModel):
    name: str
    description: str | None = None
    allowed_values: list[str] = Field(min_length=1)
    # Optional coarser classes the classifier predicts: group -> the values it contains.
    groups: dict[str, list[str]] | None = None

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
