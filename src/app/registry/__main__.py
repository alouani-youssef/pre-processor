"""CLI for model registry operations: register, publish, rollback, list."""

import argparse
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy.orm import Session

from app.persistence.db import create_db_engine
from settings import get_settings

from .service import get_active_deployment, list_versions, publish, register_package, rollback


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Model registry and deployment CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    reg_p = sub.add_parser("register", help="Register an immutable model package")
    reg_p.add_argument("package_dir", type=Path)

    pub_p = sub.add_parser("publish", help="Publish a registered model version")
    pub_p.add_argument("use_case")
    pub_p.add_argument("version")
    pub_p.add_argument("--environment", default="default")
    pub_p.add_argument("--deployed-by", default="cli")

    rb_p = sub.add_parser("rollback", help="Roll back the active deployment")
    rb_p.add_argument("use_case")
    rb_p.add_argument("--environment", default="default")
    rb_p.add_argument("--target-version", default=None)
    rb_p.add_argument("--deployed-by", default="cli")

    ls_p = sub.add_parser("list", help="List registered model versions")
    ls_p.add_argument("use_case")
    ls_p.add_argument("--environment", default="default")

    args = parser.parse_args(argv)
    engine = create_db_engine(get_settings())
    try:
        with Session(engine) as session:
            if args.command == "register":
                mv = register_package(session, args.package_dir)
                print(f"Registered {mv.use_case}/{mv.version} (checksum={mv.checksum[:12]})")
            elif args.command == "publish":
                dep = publish(
                    session,
                    args.use_case,
                    args.version,
                    environment=args.environment,
                    deployed_by=args.deployed_by,
                )
                print(f"Published {args.use_case}/{args.version} -> deployment #{dep.id}")
            elif args.command == "rollback":
                dep = rollback(
                    session,
                    args.use_case,
                    environment=args.environment,
                    target_version=args.target_version,
                    deployed_by=args.deployed_by,
                )
                print(f"Rolled back {args.use_case} -> deployment #{dep.id}")
            elif args.command == "list":
                active = get_active_deployment(session, args.use_case, environment=args.environment)
                active_id = active.model_version_id if active is not None else None
                for mv in list_versions(session, args.use_case):
                    marker = "*" if mv.id == active_id else " "
                    print(
                        f"{marker} {mv.version} "
                        f"(ontology=v{mv.ontology_version}, {mv.package_path})"
                    )
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
