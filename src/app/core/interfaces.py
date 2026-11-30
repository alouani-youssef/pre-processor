"""Engine interfaces. Implementations arrive in later phases."""

from typing import Protocol

from .contracts import (
    Entity,
    IntentPrediction,
    LanguageCode,
    LanguageDetection,
    ProcessedText,
    ProcessingContext,
)


class LanguageDetector(Protocol):
    def detect(self, text: str) -> LanguageDetection: ...


class LanguageProcessor(Protocol):
    def process(self, text: str, language: LanguageCode) -> ProcessedText: ...


class EntityExtractor(Protocol):
    name: str

    def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]: ...


class IntentClassifier(Protocol):
    def predict(self, text: str, ctx: ProcessingContext) -> IntentPrediction: ...
