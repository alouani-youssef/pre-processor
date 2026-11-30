"""Typed contracts shared by every engine. No FastAPI or SQLAlchemy imports here."""

from .context import ProcessingContext, validate_timezone
from .dataset import AnnotatedLabel, AnnotatedSpan, DatasetExample
from .entities import Entity, EntityRole
from .inference import InferenceOptions, InferenceRequest, InferenceResponse, ResponseMetadata
from .intents import IntentCandidate, IntentPrediction
from .labels import MessageLabel
from .language import SUPPORTED_LANGUAGES, DetectedLanguage, LanguageCode
from .slots import SlotSource, SlotStatus, SlotValue
from .use_case import (
    EntityDefinition,
    EntityType,
    ExtractorHint,
    IntentDefinition,
    LabelDefinition,
    SlotDefinition,
    UseCase,
)

__all__ = [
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
    "Entity",
    "EntityRole",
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
    "validate_timezone",
]
