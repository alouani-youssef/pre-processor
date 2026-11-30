"""Use-case ontology schema (spec §7.2): intents, span entities, labels and slots."""

from collections import Counter
from collections.abc import Iterable
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from ._base import FrozenModel
from .entities import EntityRole
from .language import LanguageCode

EntityType = Literal[
    "person", "phone", "email", "number", "date", "time", "reference", "text", "status"
]
ExtractorHint = Literal["duckling", "pattern", "dictionary", "ner"]


class IntentDefinition(FrozenModel):
    name: str = Field(pattern=r"^[a-z_]+\.[a-z_]+$")
    description: str | None = None


class EntityDefinition(FrozenModel):
    name: str
    kind: Literal["span"] = "span"
    type: EntityType
    extractor_hint: ExtractorHint | None = None
    allowed_values: list[str] | None = None


class LabelDefinition(FrozenModel):
    name: str
    allowed_values: list[str] = Field(min_length=1)


class SlotDefinition(FrozenModel):
    name: str
    accepted_entities: list[str] = Field(min_length=1)
    required: bool = False
    accepts_roles: list[EntityRole] = Field(default_factory=list)
    default: Any = None


def _duplicates(names: Iterable[str]) -> list[str]:
    return [name for name, count in Counter(names).items() if count > 1]


class UseCase(FrozenModel):
    name: str
    version: int = Field(ge=1)
    languages: list[LanguageCode] = Field(min_length=1)
    intents: list[IntentDefinition]
    entities: list[EntityDefinition]
    labels: list[LabelDefinition] = Field(default_factory=list)
    slots: dict[str, list[SlotDefinition]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        for kind, names in (
            ("intent", [i.name for i in self.intents]),
            ("entity", [e.name for e in self.entities]),
            ("label", [lb.name for lb in self.labels]),
        ):
            for name in _duplicates(names):
                raise ValueError(f"duplicate {kind} name: {name}")

        entity_names = {e.name for e in self.entities}
        for name in sorted(entity_names & {lb.name for lb in self.labels}):
            raise ValueError(f"name used by both an entity and a label: {name}")

        intent_names = {i.name for i in self.intents}
        for intent, slots in self.slots.items():
            if intent not in intent_names:
                raise ValueError(f"slots.{intent}: unknown intent")
            for slot_name in _duplicates(s.name for s in slots):
                raise ValueError(f"slots.{intent}: duplicate slot '{slot_name}'")
            for slot in slots:
                for entity in slot.accepted_entities:
                    if entity not in entity_names:
                        raise ValueError(f"slots.{intent}.{slot.name}: unknown entity '{entity}'")
        return self

    def slots_for(self, intent: str) -> list[SlotDefinition]:
        return list(self.slots.get(intent, []))
