"""Discovery of registered use cases under `USE_CASES_DIR`.

A use case is a folder `<USE_CASES_DIR>/<name>/def.yaml` whose `name:` equals the folder
name, so one identifier is used by training, evaluation and inference.
"""

import re
from dataclasses import dataclass
from pathlib import Path

from app.core.contracts import UseCase

from .loader import load_use_case

_NAME = re.compile(r"[A-Za-z0-9_-]{1,100}")


class UseCaseNotFoundError(LookupError):
    """No registered use case with this name."""


class UseCaseNameMismatchError(ValueError):
    """The folder name differs from the `name:` declared in its `def.yaml`."""


@dataclass(frozen=True)
class UseCaseError:
    """Why a use-case folder was skipped: the exception class name and its message."""

    kind: str
    message: str


def use_case_def_path(use_cases_dir: Path, name: str) -> Path:
    """Return `<use_cases_dir>/<name>/def.yaml`, refusing names that escape the directory."""
    root = use_cases_dir.resolve()
    folder = use_cases_dir / name
    if (
        not _NAME.fullmatch(name)
        or not folder.is_dir()
        or folder.resolve().parent != root
    ):
        raise UseCaseNotFoundError(f"use case not found: {name}")
    path = folder / "def.yaml"
    if not path.is_file():
        raise UseCaseNotFoundError(f"use case not found: {name}")
    return path


def load_registered_use_case(use_cases_dir: Path, name: str) -> UseCase:
    """Load a registered use case and check that its folder and `name:` agree."""
    use_case = load_use_case(use_case_def_path(use_cases_dir, name))
    if use_case.name != name:
        raise UseCaseNameMismatchError(
            f"folder {name!r} declares use case {use_case.name!r}; they must be equal"
        )
    return use_case


def dataset_availability(use_cases_dir: Path, use_case: UseCase) -> dict[str, dict[str, bool]]:
    """Which `train.yaml` / `eval.yaml` files exist for each configured language."""
    folder = use_cases_dir / use_case.name
    return {
        lang: {split: (folder / lang / f"{split}.yaml").is_file() for split in ("train", "eval")}
        for lang in use_case.languages
    }


def discover_use_cases(use_cases_dir: Path) -> tuple[dict[str, UseCase], dict[str, UseCaseError]]:
    """Return valid use cases by name, and the error for folders that were skipped.

    Folders without a `def.yaml` (e.g. a use case still being written) are ignored silently.
    """
    found: dict[str, UseCase] = {}
    errors: dict[str, UseCaseError] = {}
    if not use_cases_dir.is_dir():
        return found, errors
    for folder in sorted(p for p in use_cases_dir.iterdir() if p.is_dir()):
        if not (folder / "def.yaml").is_file():
            continue
        try:
            found[folder.name] = load_registered_use_case(use_cases_dir, folder.name)
        except Exception as exc:
            errors[folder.name] = UseCaseError(type(exc).__name__, str(exc))
    return found, errors
