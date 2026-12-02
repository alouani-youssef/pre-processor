"""OpenAPI (Swagger) metadata shared by the routers: tags, error schema, error responses."""

from typing import Any

from pydantic import BaseModel, Field

API_DESCRIPTION = """
Trainable, extractive NLU engine: language, intent, entities and slots from free text.

Models are addressed Docker-style as `<use_case>[:<version>]`. A bare name means
`<use_case>:latest`, and `latest` resolves to the use case's active version.
"""

OPENAPI_TAGS: list[dict[str, Any]] = [
    {"name": "health", "description": "Liveness and readiness probes."},
    {
        "name": "language",
        "description": "Layer 0: language detection, normalization and tokenization.",
    },
    {
        "name": "inference",
        "description": "Full NLU pipeline: intent, entities, slots and labels of a message.",
    },
    {
        "name": "models",
        "description": "Servable models (`<use_case>:<version>`) and their metrics.",
    },
    {
        "name": "training",
        "description": "Use-case catalog and asynchronous training jobs.",
    },
    {"name": "evaluation", "description": "On-demand end-to-end evaluation of a use case."},
    {"name": "studio", "description": "Read-only views of use cases for the Studio UI."},
]


class ErrorResponse(BaseModel):
    """FastAPI's error body for `HTTPException`."""

    detail: str = Field(examples=["unknown model: reservation_management:v9"])


_ERROR_DESCRIPTIONS = {
    404: "Unknown use case, model version, job or dataset.",
    409: "The version is already used for different training inputs.",
    503: "A required model or service is unavailable.",
}


def error_responses(*codes: int) -> dict[int | str, dict[str, Any]]:
    """`responses=` entries documenting `HTTPException` codes with `ErrorResponse`.

    422 is not listed: FastAPI documents its validation error body itself.
    """
    return {
        code: {"model": ErrorResponse, "description": _ERROR_DESCRIPTIONS[code]}
        for code in codes
    }
