"""HTTP request/response schemas for `/v1`.

These are the public contract. They are mapped from the internal contracts in
`app.core.contracts` and never reuse them directly (TECHNICAL_SPECS §8).
"""

from typing import Any, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from app.core.contracts import (
    DetectionStatus,
    Entity,
    EntityRole,
    InferenceOptions,
    InferenceRequest,
    InferenceResponse,
    IntentCandidate,
    LanguageCode,
    LanguageDetection,
    MessageLabel,
    NormalizedText,
    SlotStatus,
    SlotValue,
    validate_timezone,
)
from app.core.contracts import Token as TokenContract
from app.language.capabilities import Capability

MAX_TEXT_LENGTH = 10_000
# Parsed texts include long documents (job postings reach ~25k characters).
MAX_PARSE_TEXT_LENGTH = 50_000


class _Schema(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TextRequest(_Schema):
    text: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)


class CandidateLanguage(_Schema):
    code: str
    confidence: float | None


class DetectResponse(_Schema):
    status: DetectionStatus
    language: LanguageCode | None
    confidence: float | None
    candidates: list[CandidateLanguage]

    @classmethod
    def from_detection(cls, detection: LanguageDetection) -> Self:
        return cls(
            status=detection.status,
            language=detection.language,
            confidence=detection.confidence,
            candidates=[
                CandidateLanguage(code=c.code, confidence=c.confidence)
                for c in detection.candidates
            ],
        )


class NormalizeResponse(_Schema):
    original: str
    text: str
    lowered: str
    spans: list[tuple[int, int]] = Field(
        description="spans[i] is the [start, end) range of `original` that text[i] came from"
    )

    @classmethod
    def from_normalized(cls, normalized: NormalizedText) -> Self:
        return cls(
            original=normalized.original,
            text=normalized.text,
            lowered=normalized.lowered,
            spans=list(normalized.spans),
        )


class TokenResponse(_Schema):
    """`start`/`end` are offsets in the original text; `norm_*` in the normalized text."""

    text: str
    lower: str
    start: int
    end: int
    norm_start: int
    norm_end: int
    shape: str
    prefix: str
    suffix: str
    is_alpha: bool
    is_digit: bool
    is_punct: bool
    like_num: bool
    has_vector: bool

    @classmethod
    def from_token(cls, token: TokenContract) -> Self:
        return cls.model_validate(token.model_dump())


class TokenizeResponse(_Schema):
    detection: DetectResponse
    tokens: list[TokenResponse] | None = Field(
        description="null unless detection.status is 'detected': the engine never guesses"
    )


class ProcessResponse(_Schema):
    detection: DetectResponse
    normalized: NormalizeResponse
    tokens: list[TokenResponse] | None = Field(
        description="null unless detection.status is 'detected': the engine never guesses"
    )


class LanguageInfo(_Schema):
    code: LanguageCode
    capabilities: list[Capability]


class LanguagesResponse(_Schema):
    languages: list[LanguageInfo]


class ParseOptionsSchema(_Schema):
    include_entities: bool = True
    include_slots: bool = True
    include_intents: bool = True


class ParseRequest(_Schema):
    """Parse input. The language is always detected, so it is not part of the request.
    `fields` carries a document use case's extra inputs (its `input_fields`)."""

    text: str = Field(min_length=1, max_length=MAX_PARSE_TEXT_LENGTH)
    reference_time: AwareDatetime
    timezone: str
    options: ParseOptionsSchema = Field(default_factory=ParseOptionsSchema)
    fields: dict[str, str] = Field(default_factory=dict)

    _check_timezone = field_validator("timezone")(validate_timezone)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank")
        return value

    def to_contract(self) -> InferenceRequest:
        return InferenceRequest(
            text=self.text,
            reference_time=self.reference_time,
            timezone=self.timezone,
            options=InferenceOptions(
                include_entities=self.options.include_entities,
                include_slots=self.options.include_slots,
                include_intents=self.options.include_intents,
            ),
            fields=self.fields,
        )


class ParseLanguageSchema(_Schema):
    code: str
    confidence: float | None = None


class ParseIntentSchema(_Schema):
    name: str
    confidence: float


class ParseEntitySchema(_Schema):
    type: str
    raw: str
    value: Any
    start: int
    end: int
    extractor: str
    confidence: float | None = None
    role: EntityRole | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_entity(cls, entity: Entity) -> Self:
        return cls.model_validate(entity.model_dump())


class RejectedCandidateSchema(_Schema):
    value: Any
    start: int
    end: int
    confidence: float | None = None
    reason: str


class ParseSlotSchema(_Schema):
    value: Any = None
    type: str
    required: bool
    status: SlotStatus
    source: str | None = None
    confidence: float | None = None
    reason: str | None = None
    rejected: list[RejectedCandidateSchema] = Field(default_factory=list)

    @classmethod
    def from_slot(cls, slot: SlotValue) -> Self:
        return cls.model_validate(slot.model_dump())


class ParseLabelSchema(_Schema):
    name: str
    value: str

    @classmethod
    def from_label(cls, label: MessageLabel) -> Self:
        return cls.model_validate(label.model_dump())


class ParseMetadataSchema(_Schema):
    model: str | None = Field(
        description="Resolved reference of the model that answered",
        examples=["reservation_management:v1.1.0"],
    )
    use_case: str | None
    model_version: str | None
    processing_time_ms: float


class ParseResponse(_Schema):
    text: str
    language: ParseLanguageSchema
    intent: ParseIntentSchema | None
    intents: list[ParseIntentSchema]
    entities: list[ParseEntitySchema]
    slots: dict[str, ParseSlotSchema]
    labels: list[ParseLabelSchema]
    missing_slots: list[str]
    metadata: ParseMetadataSchema

    @classmethod
    def from_inference(cls, resp: InferenceResponse) -> Self:
        return cls(
            text=resp.text,
            language=ParseLanguageSchema(
                code=resp.language.code, confidence=resp.language.confidence
            ),
            intent=_to_intent_schema(resp.intent) if resp.intent is not None else None,
            intents=[_to_intent_schema(c) for c in resp.intents],
            entities=[ParseEntitySchema.from_entity(e) for e in resp.entities],
            slots={k: ParseSlotSchema.from_slot(v) for k, v in resp.slots.items()},
            labels=[ParseLabelSchema.from_label(lb) for lb in resp.labels],
            missing_slots=list(resp.missing_slots),
            metadata=ParseMetadataSchema(
                model=(
                    f"{resp.metadata.use_case}:{resp.metadata.model_version}"
                    if resp.metadata.use_case and resp.metadata.model_version
                    else None
                ),
                use_case=resp.metadata.use_case,
                model_version=resp.metadata.model_version,
                processing_time_ms=resp.metadata.processing_time_ms,
            ),
        )


def _to_intent_schema(candidate: IntentCandidate) -> ParseIntentSchema:
    return ParseIntentSchema(name=candidate.name, confidence=candidate.confidence)


class ModelInfo(_Schema):
    model: str = Field(
        description="`<use_case>:<version>`, usable as `?model=` on `/v1/parse` and `/v1/metrics`"
    )
    use_case: str
    version: str
    active: bool = Field(description="Whether `<use_case>:latest` resolves to this version")
    loaded: bool = Field(description="Whether the version is loaded in memory")


class ModelsResponse(_Schema):
    models: list[ModelInfo]


class TrainingRequest(_Schema):
    use_case: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    version: str | None = Field(
        default=None, min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,99}$"
    )
    language: Literal["en", "fr", "all"] = "all"


class EvaluationStatusSchema(_Schema):
    """Asynchronous evaluation of the trained version, queued once training succeeds."""

    status: Literal["pending", "running", "succeeded", "failed", "skipped"]
    error: str | None = None
    started_at: str | None = None
    finished_at: str | None = None


class TrainingStatusResponse(_Schema):
    model: str = Field(description="`<use_case>:<version>`; also the job id")
    use_case: str
    version: str
    status: Literal["queued", "training", "succeeded", "failed"] = Field(
        description="Training status; evaluation progress is in `evaluation`"
    )
    languages: list[str]
    training_fingerprint: str | None
    submitted_at: str | None
    started_at: str | None
    finished_at: str | None
    error: str | None
    evaluation: EvaluationStatusSchema


class TrainingAcceptedResponse(_Schema):
    accepted: bool
    model: str
    status: str
    reused: bool = Field(
        description="True when these training inputs already have a version or a running job"
    )
    status_url: str = Field(description="Poll this for the job status")


class UseCaseInfo(_Schema):
    name: str
    valid: bool
    error: str | None = None
    error_message: str | None = None
    ontology_version: int | None = None
    languages: list[str] = Field(default_factory=list)
    datasets: dict[str, dict[str, bool]] = Field(default_factory=dict)
    trainable_languages: list[str] = Field(default_factory=list)
    models: list[str] = Field(default_factory=list)


class UseCasesResponse(_Schema):
    use_cases: list[UseCaseInfo]


class UseCaseDetailResponse(_Schema):
    name: str
    ontology_version: int
    revision: str = Field(description="SHA-256 of the use case's `def.yaml`")
    ontology: dict[str, Any]
    datasets: dict[str, dict[str, bool]]


class StudioSpan(_Schema):
    type: str
    value: str
    start: int
    end: int
    normalized: Any = None
    role: str | None = None
    invalid: bool = Field(
        default=False, description="True when the offsets do not select exactly `value`"
    )


class StudioLabel(_Schema):
    type: str
    value: str
    normalized: Any = None


class StudioExample(_Schema):
    id: str
    text: str
    intent: str
    spans: list[StudioSpan]
    labels: list[StudioLabel]


class StudioIssue(_Schema):
    severity: Literal["error", "warning"]
    code: str
    example_id: str | None
    message: str


class StudioPageExample(StudioExample):
    issues: list[StudioIssue] = Field(description="Validation issues whose id is this example's")


class DatasetFacets(_Schema):
    """Example counts per value, each over every filter except its own dimension."""

    intents: dict[str, int]
    entities: dict[str, int]
    roles: dict[str, int]
    labels: dict[str, int]
    issues: dict[str, int] = Field(description="`any`, `error` and `warning` example counts")


class DatasetResponse(_Schema):
    use_case: str
    language: str
    split: Literal["train", "eval"]
    header: dict[str, Any] = Field(description="The `dataset` mapping without `examples`")
    examples: list[StudioPageExample] = Field(description="The requested page, in file order")
    total: int = Field(description="Examples matching the filters")
    total_all: int = Field(description="Examples in the file")
    offset: int
    limit: int
    facets: DatasetFacets
    issue_totals: dict[str, int] = Field(description="`error` / `warning` issues in the file")
    file_issues: list[StudioIssue] = Field(
        description="Issues with no example id, or an id matching no example in the file"
    )
    revision: str = Field(description="SHA-256 of the dataset file")


class VersionInfo(_Schema):
    model: str = Field(examples=["reservation_management:v1.0.0"])
    version: str
    status: str | None = Field(description="Training job status; null without a job record")
    error: str | None
    submitted_at: str | None
    started_at: str | None
    finished_at: str | None
    evaluation: EvaluationStatusSchema | None
    has_artifacts: bool = Field(description="The version's artifact folder exists")
    has_training_record: bool = Field(description="`training.json` exists")
    has_evaluation: bool = Field(description="`evaluation.json` exists")
    active: bool | None = Field(description="Null when no model store is running")
    loaded: bool | None = Field(description="Null when no model store is running")


class VersionsResponse(_Schema):
    use_case: str
    versions: list[VersionInfo] = Field(description="Newest version first")


class ModelMetricsResponse(_Schema):
    model: str = Field(
        description="Resolved reference `<use_case>:<version>` (`latest` is never returned)",
        examples=["reservation_management:v1.0.0"],
    )
    evaluation: dict[str, Any] | None = Field(
        description="End-to-end evaluation report; null until the version has been evaluated"
    )
    evaluated_at: str | None = Field(description="When the evaluation report was written")
    training: dict[str, dict[str, Any]] = Field(
        description='Training-time metrics: `{"classifiers": {lang: ...}, "slots": {lang: ...}}`'
    )
