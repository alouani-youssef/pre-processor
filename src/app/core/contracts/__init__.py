"""Typed contracts shared by every engine. No FastAPI or SQLAlchemy imports here."""

from .constraints import (
    CONSTRAINT_MODELS,
    Constraints,
    DateConstraints,
    EmailConstraints,
    EntityType,
    NumberConstraints,
    PersonConstraints,
    PhoneConstraints,
    RatingConstraints,
    ReferenceConstraints,
    StatusConstraints,
    TextConstraints,
    TimeConstraints,
    loosened_keys,
    parse_constraints,
)
from .context import ProcessingContext, validate_timezone
from .dataset import AnnotatedLabel, AnnotatedSpan, DatasetExample
from .entities import Entity, EntityRole, RejectedEntity, ResolvedEntities
from .inference import InferenceOptions, InferenceRequest, InferenceResponse, ResponseMetadata
from .intents import IntentCandidate, IntentPrediction
from .labels import MessageLabel
from .language import (
    SUPPORTED_LANGUAGES,
    DetectedLanguage,
    DetectionStatus,
    LanguageCode,
    LanguageDetection,
)
from .slots import RejectedCandidate, SlotSource, SlotStatus, SlotValue
from .text import CharSpan, NormalizedText, ProcessedText, Token
from .use_case import (
    NONE_INTENT,
    EntityDefinition,
    ExtractorHint,
    IntentDefinition,
    LabelDefinition,
    SlotDefinition,
    Thresholds,
    UseCase,
)
from .values import NumberValue, OpenBound

__all__ = [
    "CharSpan",
    "NormalizedText",
    "ProcessedText",
    "Token",
    "CONSTRAINT_MODELS",
    "NONE_INTENT",
    "Thresholds",
    "Constraints",
    "DateConstraints",
    "EmailConstraints",
    "NumberConstraints",
    "PersonConstraints",
    "PhoneConstraints",
    "RatingConstraints",
    "ReferenceConstraints",
    "StatusConstraints",
    "TextConstraints",
    "TimeConstraints",
    "loosened_keys",
    "parse_constraints",
    "SUPPORTED_LANGUAGES",
    "AnnotatedLabel",
    "AnnotatedSpan",
    "DatasetExample",
    "EntityDefinition",
    "EntityType",
    "ExtractorHint",
    "IntentDefinition",
    "LabelDefinition",
    "SlotDefinition",
    "UseCase",
    "DetectedLanguage",
    "DetectionStatus",
    "LanguageDetection",
    "Entity",
    "EntityRole",
    "RejectedEntity",
    "ResolvedEntities",
    "InferenceOptions",
    "InferenceRequest",
    "InferenceResponse",
    "IntentCandidate",
    "IntentPrediction",
    "LanguageCode",
    "MessageLabel",
    "ProcessingContext",
    "ResponseMetadata",
    "SlotSource",
    "SlotStatus",
    "SlotValue",
    "RejectedCandidate",
    "OpenBound",
    "NumberValue",
    "validate_timezone",
]
