"""CLI for building and verifying immutable model packages."""

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from app.use_cases.loader import load_use_case
from settings import get_settings

from .package import build_package, verify_package


def main(argv: Sequence[str] | None = None) -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Build or verify model packages")
    sub = parser.add_subparsers(dest="command", required=True)

    build_p = sub.add_parser("build", help="Build an immutable model package")
    build_p.add_argument("--version", required=True)
    build_p.add_argument("--use-case", type=Path, default=settings.use_case_path)
    build_p.add_argument("--artifacts", type=Path, default=settings.artifacts_dir)
    build_p.add_argument("--packages-dir", type=Path, default=Path("packages"))
    build_p.add_argument("--evaluation", type=Path, default=None)

    verify_p = sub.add_parser("verify", help="Verify a model package's checksums")
    verify_p.add_argument("package_dir", type=Path)

    args = parser.parse_args(argv)
    if args.command == "build":
        use_case = load_use_case(args.use_case)
        evaluation = (
            json.loads(args.evaluation.read_text(encoding="utf-8"))
            if args.evaluation is not None
            else None
        )
        preprocessing = {
            "fasttext_model": str(settings.fasttext_model_path),
            "spacy_models": settings.spacy_models,
            "language_threshold": settings.language_threshold,
            "language_floor": settings.language_floor,
        }
        pkg_dir, manifest = build_package(
            version=args.version,
            use_case=use_case,
            artifacts_dir=args.artifacts,
            packages_dir=args.packages_dir,
            evaluation=evaluation,
            preprocessing=preprocessing,
        )
        print(
            f"Built package {manifest.use_case}/{manifest.version} "
            f"at {pkg_dir} ({len(manifest.files)} files)"
        )
        return 0

    manifest = verify_package(args.package_dir)
    print(f"Verified {manifest.use_case}/{manifest.version} ({len(manifest.files)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
