"""Engine interfaces. Implementations arrive in later phases."""

from typing import Protocol

from .contracts import DetectedLanguage, Entity, IntentPrediction, ProcessingContext


class LanguageDetector(Protocol):
    def detect(self, text: str) -> DetectedLanguage: ...


class EntityExtractor(Protocol):
    name: str

    def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]: ...


class IntentClassifier(Protocol):
    def predict(self, text: str, ctx: ProcessingContext) -> IntentPrediction: ...
