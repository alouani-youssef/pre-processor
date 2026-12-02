"""CLI for Phase 7 end-to-end evaluation and threshold calibration."""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app.artifacts import latest_artifact_version
from app.core.contracts import Entity, LanguageCode, ProcessingContext, UseCase
from app.core.interfaces import EntityExtractor
from app.extraction.aggregation import resolve
from app.extraction.candidates import extract_candidates
from app.extraction.constraints import check
from app.extraction.dictionary import StatusDictionary
from app.extraction.duckling import DucklingExtractor
from app.extraction.patterns import (
    EmailExtractor,
    PhoneExtractor,
    RatingExtractor,
    ReferenceExtractor,
)
from app.training.jobs import JobStore, save_evaluation_report
from app.use_cases.loader import load_use_case
from settings import get_settings

from .end_to_end import ExtractFn, evaluate_all


def _build_extractor(
    use_case: UseCase, duckling_url: str, client: httpx.Client
) -> ExtractFn:
    status = next((d for d in use_case.entities if d.type == "status"), None)
    first: list[EntityExtractor] = [
        ReferenceExtractor(),
        EmailExtractor(),
        PhoneExtractor(),
        RatingExtractor(),
    ]
    if status is not None:
        first.append(StatusDictionary(status.aliases or {}, status.allowed_values or []))
    then: list[EntityExtractor] = [DucklingExtractor(client, duckling_url)]

    def extract(text: str, ctx: ProcessingContext) -> list[Entity]:
        found = resolve(extract_candidates(text, ctx, first, then)).entities
        return check(found, use_case.entities, ctx)

    return extract


def main(argv: Sequence[str] | None = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="End-to-end evaluation & calibration")
    parser.add_argument("--use-case", type=Path, default=settings.use_case_path)
    parser.add_argument("--artifacts", type=Path, default=settings.artifacts_dir)
    parser.add_argument("--version", default=None)
    parser.add_argument("--duckling-url", default=settings.duckling_url)
    parser.add_argument("--no-calibrate", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="do not save the report as the version's evaluation.json (served by /v1/metrics)",
    )
    args = parser.parse_args(argv)

    use_case = load_use_case(args.use_case)
    version = args.version or settings.model_versions.get(use_case.name) or latest_artifact_version(
        args.artifacts, use_case.name, list(use_case.languages)
    )
    if version is None:
        parser.error("no complete versioned artifacts found for this use case")
    eval_paths: dict[LanguageCode, Path] = {
        lang: args.use_case.parent / lang / "eval.yaml"
        for lang in use_case.languages
    }

    with httpx.Client(timeout=settings.duckling_timeout_seconds) as client:
        extract_fn = _build_extractor(use_case, args.duckling_url, client)
        report = evaluate_all(
            use_case=use_case,
            artifacts_dir=args.artifacts,
            version=version,
            eval_paths=eval_paths,
            extract_fn=extract_fn,
            calibrate=not args.no_calibrate,
        )

    if not args.no_save:
        saved = save_evaluation_report(args.artifacts, use_case.name, version, report)
        store = JobStore(args.artifacts)
        if store.read(use_case.name, version) is not None:
            now = datetime.now(UTC).isoformat()
            evaluation = {"status": "succeeded", "error": None}
            evaluation.update(started_at=now, finished_at=now)
            store.update(use_case.name, version, evaluation=evaluation)
        print(f"saved {saved}", file=sys.stderr)

    rendered = json.dumps(report, indent=2)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
