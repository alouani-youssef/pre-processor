import re
from pathlib import Path

import yaml
from pydantic import ValidationError

from app.core.contracts import LabelDefinition, UseCase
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
        use_case = UseCase.model_validate(data)
    except ValidationError as exc:
        problems = "\n".join(
            f"  - {'.'.join(str(part) for part in err['loc']) or '<root>'}: {err['msg']}"
            for err in exc.errors()
        )
        raise UseCaseValidationError(f"{path}: invalid use case\n{problems}") from exc
    _check_files(path, use_case)
    return use_case


def resolve_use_case_file(def_path: Path, relative: str) -> Path:
    """A file referenced by `def.yaml`: relative to its folder and inside it, and present."""
    if Path(relative).is_absolute():
        raise UseCaseValidationError(f"{def_path}: '{relative}' must be a relative path")
    folder = def_path.parent.resolve()
    target = (folder / relative).resolve()
    if not target.is_relative_to(folder):
        raise UseCaseValidationError(f"{def_path}: '{relative}' is outside the use case folder")
    if not target.is_file():
        raise UseCaseValidationError(f"{def_path}: referenced file not found: {relative}")
    return target


def _check_files(path: Path, use_case: UseCase) -> None:
    for name, ref in use_case.dictionaries.items():
        try:
            resolve_use_case_file(path, ref.file)
        except UseCaseValidationError as exc:
            raise UseCaseValidationError(f"dictionaries.{name}: {exc}") from exc
    for label in use_case.labels:
        if label.rules is not None:
            _check_rules(path, label)


def _check_rules(path: Path, label: LabelDefinition) -> None:
    assert label.rules is not None
    where = f"{path}: labels.{label.name}.rules"
    try:
        rules_path = resolve_use_case_file(path, label.rules.file)
    except UseCaseValidationError as exc:
        raise UseCaseValidationError(f"labels.{label.name}.rules: {exc}") from exc
    try:
        data = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise UseCaseValidationError(f"{where}: cannot read {label.rules.file}: {exc}") from exc
    key = label.rules.key or label.name
    entries = data.get(key) if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        raise UseCaseValidationError(f"{where}: no rules under '{key}' in {label.rules.file}")
    allowed = set(label.allowed_values)
    for i, entry in enumerate(entries):
        if not (
            isinstance(entry, dict)
            and isinstance(entry.get("pattern"), str)
            and isinstance(entry.get("value"), str)
        ):
            raise UseCaseValidationError(f"{where}[{i}]: needs a 'pattern' and a 'value'")
        try:
            re.compile(entry["pattern"])
        except re.error as exc:
            raise UseCaseValidationError(f"{where}[{i}]: invalid pattern: {exc}") from exc
        if entry["value"] not in allowed:
            raise UseCaseValidationError(
                f"{where}[{i}]: value '{entry['value']}' is not an allowed value"
            )
