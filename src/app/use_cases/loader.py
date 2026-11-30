from pathlib import Path

import yaml
from pydantic import ValidationError

from app.core.contracts import UseCase
from app.core.exceptions import UseCaseValidationError


def load_use_case(path: Path) -> UseCase:
    """Read a use-case YAML file and validate it; every failure is a UseCaseValidationError."""
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise UseCaseValidationError(f"use case file not found: {path}") from exc
    except OSError as exc:
        raise UseCaseValidationError(f"cannot read use case file {path}: {exc}") from exc

    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise UseCaseValidationError(f"{path}: invalid YAML: {exc}") from exc

    if not isinstance(data, dict):
        raise UseCaseValidationError(f"{path}: top level must be a mapping")

    try:
        return UseCase.model_validate(data)
    except ValidationError as exc:
        problems = "\n".join(
            f"  - {'.'.join(str(part) for part in err['loc']) or '<root>'}: {err['msg']}"
            for err in exc.errors()
        )
        raise UseCaseValidationError(f"{path}: invalid use case\n{problems}") from exc
