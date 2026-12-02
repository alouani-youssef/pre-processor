"""Model version store and startup loader (Phase 8)."""

import httpx
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.artifacts import (
    artifact_version_dir,
    best_servable_artifact_version,
    servable_languages,
)
from app.core.interfaces import LanguageDetector
from app.readiness import DependencyStatus
from app.registry import get_active_deployment
from app.use_cases.loader import load_use_case
from settings import Settings

from .engine import InferenceEngine


class UnknownModelVersionError(KeyError):
    """Raised when a requested model version is not loaded in the store."""


class ModelStore:
    """Holds loaded `InferenceEngine` instances keyed by version string."""

    def __init__(self) -> None:
        self._engines: dict[str, InferenceEngine] = {}
        self.active_version: str | None = None

    def register(self, engine: InferenceEngine, *, activate: bool = False) -> None:
        self._engines[engine.version] = engine
        if activate or self.active_version is None:
            self.active_version = engine.version

    def get(self, version: str | None = None) -> InferenceEngine | None:
        if version is None:
            if self.active_version is None:
                return None
            return self._engines.get(self.active_version)
        if version not in self._engines:
            raise UnknownModelVersionError(f"unknown model version: {version}")
        return self._engines[version]

    def versions(self) -> list[str]:
        return list(self._engines.keys())


def _active_version_from_db(db_engine: Engine | None, use_case_name: str) -> str | None:
    if db_engine is None:
        return None
    try:
        with Session(db_engine) as session:
            dep = get_active_deployment(session, use_case_name)
            return dep.model_version.version if dep is not None else None
    except SQLAlchemyError:
        return None


def load_model_store(
    settings: Settings,
    *,
    client: httpx.Client,
    detector: LanguageDetector | None = None,
    db_engine: Engine | None = None,
) -> tuple[ModelStore, dict[str, DependencyStatus]]:
    """Load packaged models (or dev artifacts fallback) into a `ModelStore`."""
    store = ModelStore()
    statuses: dict[str, DependencyStatus] = {}

    try:
        use_case = load_use_case(settings.use_case_path)
    except Exception as exc:
        statuses["inference"] = DependencyStatus(ok=False, detail=type(exc).__name__)
        return store, statuses

    uc_packages_dir = settings.packages_dir / use_case.name
    package_dirs = (
        sorted(
            p
            for p in uc_packages_dir.iterdir()
            if p.is_dir() and (p / "manifest.json").is_file()
        )
        if uc_packages_dir.is_dir()
        else []
    )

    preferred = settings.model_version or _active_version_from_db(db_engine, use_case.name)

    if package_dirs:
        for pkg_dir in package_dirs:
            try:
                engine = InferenceEngine.from_package(
                    pkg_dir,
                    client=client,
                    duckling_url=settings.duckling_url,
                    detector=detector,
                )
                store.register(engine, activate=(engine.version == preferred))
            except Exception as exc:
                statuses[f"package:{pkg_dir.name}"] = DependencyStatus(
                    ok=False, detail=type(exc).__name__
                )
        if store.versions():
            if store.active_version is None or (
                preferred is not None and preferred in store.versions()
            ):
                store.active_version = (
                    preferred if preferred in store.versions() else store.versions()[-1]
                )
            statuses["inference"] = DependencyStatus(ok=True)
        else:
            statuses["inference"] = DependencyStatus(ok=False, detail="NoValidPackages")
        return store, statuses

    # Development fallback: select a complete use-case/version artifact set.
    try:
        wanted = list(use_case.languages)
        if settings.model_version:
            artifact_version = settings.model_version
            languages = servable_languages(
                artifact_version_dir(settings.artifacts_dir, use_case.name, artifact_version),
                wanted,
            )
        else:
            selected = best_servable_artifact_version(settings.artifacts_dir, use_case.name, wanted)
            artifact_version, languages = selected if selected else (None, [])
        if artifact_version is None or not languages:
            raise FileNotFoundError("no servable versioned artifacts found")
        engine = InferenceEngine.from_artifacts(
            use_case,
            settings.artifacts_dir,
            version=artifact_version,
            artifact_version=artifact_version,
            client=client,
            duckling_url=settings.duckling_url,
            detector=detector,
            languages=languages,  # type: ignore[arg-type]
        )
        store.register(engine, activate=True)
        statuses["inference"] = DependencyStatus(ok=True)
    except Exception as exc:
        statuses["inference"] = DependencyStatus(ok=False, detail=type(exc).__name__)

    return store, statuses
