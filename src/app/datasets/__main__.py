"""Dataset tooling CLI.

uv run python -m app.datasets validate  [--language en|fr|all] [--split train|eval|all]
uv run python -m app.datasets report    [...]
uv run python -m app.datasets register  [...]   (validates first; needs Postgres)
uv run python -m app.datasets prepare-jobs --cases jobs/en/cases --out uses_cases/job_description
"""

import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from app.core.contracts import UseCase
from app.core.exceptions import UseCaseValidationError
from app.use_cases.loader import load_use_case

from .report import coverage
from .validation import Issue, validate, validate_split

DEFAULT_USE_CASE = Path("uses_cases/reservation_management/def.yaml")


def _expected(
    root: Path, use_case: UseCase, languages: list[str], splits: list[str]
) -> list[tuple[str, str, Path]]:
    return [(lang, split, root / lang / f"{split}.yaml") for lang in languages for split in splits]


def _read(path: Path) -> tuple[bytes | None, Any, Issue | None]:
    """The file's bytes and parsed YAML, or the issue that prevents reading it."""
    if not path.exists():
        return None, None, Issue("error", "missing_file", None, f"{path} is missing")
    content = path.read_bytes()
    try:
        return content, yaml.safe_load(content.decode("utf-8")), None
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        reason = str(exc).splitlines()[0]
        return content, None, Issue("error", "structure", None, f"invalid YAML: {reason}")


def _print_issues(label: str, issues: list[Issue]) -> None:
    errors = sum(i.severity == "error" for i in issues)
    print(f"{label}: {errors} errors, {len(issues) - errors} warnings")
    by_code: dict[tuple[str, str], list[Issue]] = {}
    for i in issues:
        by_code.setdefault((i.severity, i.code), []).append(i)
    for (severity, code), group in sorted(by_code.items()):
        print(f"  {severity:<7} {code} ({len(group)})")
        for i in group[:10]:
            print(f"    {i.example_id or '-'}: {i.message}")
        if len(group) > 10:
            print(f"    … {len(group) - 10} more")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.datasets")
    parser.add_argument("command", choices=["validate", "report", "register", "prepare-jobs"])
    parser.add_argument("--language", choices=["en", "fr", "all"], default="all")
    parser.add_argument("--split", choices=["train", "eval", "all"], default="all")
    parser.add_argument("--use-case", type=Path, default=DEFAULT_USE_CASE)
    parser.add_argument("--root", type=Path, help="dataset folder (default: next to the use case)")
    parser.add_argument("--cases", type=Path, default=Path("jobs/en/cases"))
    parser.add_argument("--out", type=Path, default=Path("uses_cases/job_description"))
    parser.add_argument("--eval-size", type=int, default=24)
    args = parser.parse_args(argv)
    if args.command == "prepare-jobs":
        return _prepare_jobs(args.cases, args.out, args.eval_size)

    try:
        use_case = load_use_case(args.use_case)
    except UseCaseValidationError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    root = args.root or args.use_case.parent
    languages = list(use_case.languages) if args.language == "all" else [args.language]
    splits = ["train", "eval"] if args.split == "all" else [args.split]

    files = _expected(root, use_case, languages, splits)
    contents: dict[tuple[str, str], bytes] = {}
    loaded: dict[tuple[str, str], Any] = {}
    issues: dict[tuple[str, str], list[Issue]] = {}
    for lang, split, path in files:
        content, raw, problem = _read(path)
        key = (lang, split)
        if problem is not None:
            issues[key] = [problem]
            continue
        assert content is not None
        contents[key], loaded[key] = content, raw
        issues[key] = validate(raw, use_case)
    for lang in languages:
        if (lang, "train") in loaded and (lang, "eval") in loaded:
            issues[(lang, "eval")] += validate_split(
                loaded[(lang, "train")], loaded[(lang, "eval")]
            )
    has_errors = any(i.severity == "error" for found in issues.values() for i in found)

    if args.command in ("validate", "register"):
        for (lang, split), found in issues.items():
            _print_issues(f"{lang} {split}", found)
    if args.command == "report":
        for (lang, split), found in issues.items():
            if (lang, split) not in loaded:
                _print_issues(f"{lang} {split}", found)
        for (lang, split), raw in loaded.items():
            cov = coverage(raw, use_case, split="train" if split == "train" else "eval")
            print(f"\n{lang} {split}: {sum(cov.intents.values())} examples")
            for intent, n in sorted(cov.intents.items()):
                print(f"  {intent:<28}{n:>5}")
            print(f"  shortfalls ({len(cov.shortfalls)}):")
            for s in cov.shortfalls:
                print(f"    {s.target}: {s.message}")
        return 1 if len(loaded) < len(files) else 0
    if args.command == "validate":
        return 1 if has_errors else 0

    if has_errors:
        print("Not registered: fix the errors above first.", file=sys.stderr)
        return 1
    return _register(files, contents, loaded, issues, use_case)


def _register(
    files: list[tuple[str, str, Path]],
    contents: dict[tuple[str, str], bytes],
    loaded: dict[tuple[str, str], Any],
    issues: dict[tuple[str, str], list[Issue]],
    use_case: UseCase,
) -> int:
    from sqlalchemy.exc import SQLAlchemyError
    from sqlalchemy.orm import Session

    from app.persistence.db import create_db_engine
    from settings import get_settings

    from .registry import DatasetVersionConflict, bytes_checksum, register

    try:
        with Session(create_db_engine(get_settings())) as session:
            for lang, split, _path in files:
                dataset = loaded[(lang, split)]["dataset"]
                counts = Counter(i.severity for i in issues[(lang, split)])
                record = register(
                    session,
                    name=use_case.name,
                    language=lang,
                    split=split,
                    version=str(dataset["version"]),
                    checksum=bytes_checksum(contents[(lang, split)]),
                    example_count=len(dataset["examples"]),
                    entity_schema_version=(dataset.get("entity_schema") or {}).get("version"),
                    report={
                        "errors": counts["error"],
                        "warnings": counts["warning"],
                        "coverage": coverage(
                            loaded[(lang, split)], use_case, "train" if split == "train" else "eval"
                        ).as_json(),
                    },
                )
                print(f"{lang} {split}: version {record.version} recorded ({record.checksum[:12]})")
    except DatasetVersionConflict as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        print(
            f"Database unavailable ({type(exc).__name__}). Is Postgres running, and "
            "DATABASE_HOST=localhost set when outside Docker?",
            file=sys.stderr,
        )
        return 1
    return 0


def _prepare_jobs(cases: Path, out: Path, eval_size: int) -> int:
    from .jobs import prepare_jobs

    report = prepare_jobs(cases, out, eval_size)
    print(f"train {report.train}, eval {report.eval}, train codes {report.train_codes}")
    print(f"unaligned {len(report.unaligned)}")
    for id_, text in report.unaligned:
        print(f"  {id_}: {text}")
    print(f"eval-only codes ({len(report.eval_only_codes)}): {', '.join(report.eval_only_codes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
