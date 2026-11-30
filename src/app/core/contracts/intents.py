from typing import Self

from pydantic import Field, model_validator

from ._base import FrozenModel


class IntentCandidate(FrozenModel):
    name: str
    confidence: float = Field(ge=0, le=1)


class IntentPrediction(FrozenModel):
    """`intent is None` means the input was classified as unknown."""

    intent: IntentCandidate | None
    candidates: list[IntentCandidate]

    @model_validator(mode="after")
    def _intent_is_candidate(self) -> Self:
        if self.intent is not None and self.intent not in self.candidates:
            raise ValueError(f"selected intent '{self.intent.name}' is not among the candidates")
        return self
