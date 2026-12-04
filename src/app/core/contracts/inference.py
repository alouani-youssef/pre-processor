from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from ._base import FrozenModel
from .context import validate_timezone
from .entities import Entity
from .intents import IntentCandidate
from .labels import MessageLabel
from .language import DetectedLanguage, LanguageCode
from .slots import SlotValue


class InferenceOptions(FrozenModel):
    include_entities: bool = True
    include_slots: bool = True
    include_intents: bool = True


class InferenceRequest(BaseModel):
    """Public inference request (spec §8.1). The original text is kept verbatim."""

    model_config = ConfigDict(extra="forbid")

    text: str
    language: LanguageCode | None = None
    reference_time: AwareDatetime
    timezone: str
    options: InferenceOptions = Field(default_factory=InferenceOptions)
    # Optional extra inputs of a document use case (its `input_fields`, e.g. a title).
    fields: dict[str, str] = Field(default_factory=dict)

    _check_timezone = field_validator("timezone")(validate_timezone)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank")
        return value


class ResponseMetadata(FrozenModel):
    model_version: str | None
    use_case: str | None = None
    processing_time_ms: float = Field(ge=0)


class InferenceResponse(FrozenModel):
    """Public inference response (spec §8.2, plus message-level labels)."""

    text: str
    language: DetectedLanguage
    intent: IntentCandidate | None
    intents: list[IntentCandidate]
    entities: list[Entity]
    slots: dict[str, SlotValue]
    labels: list[MessageLabel]
    missing_slots: list[str]
    metadata: ResponseMetadata
