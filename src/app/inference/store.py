"""Multi-use-case, multi-version model store.

Design: docs/superpowers/specs/2026-12-02-multi-use-case-inference-design.md

Engines are keyed by `(use_case, version)`. Each use case's active version is loaded
eagerly and never evicted; other versions load on first request and are kept in an LRU
cache of at most `max_loaded` inactive engines.
"""

import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import httpx
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.artifacts import read_training_manifest, servable_languages
from app.core.contracts import UseCase
from app.core.interfaces import LanguageDetector
from app.readiness import DependencyStatus
from app.registry import get_active_deployment
from app.use_cases.catalog import discover_use_cases
from settings import Settings

from .document import DocumentEngine
from .engine import InferenceEngine

ServedEngine = InferenceEngine | DocumentEngine


class UnknownUseCaseError(KeyError):
    """The requested use case is not registered."""


class UnknownModelVersionError(KeyError):
    """The requested version does not exist for this use case."""


class ModelUnavailableError(RuntimeError):
    """The use case exists but has no servable model."""


@dataclass(frozen=True)
class ModelRef:
    """Where one `(use_case, version)` lives on disk and which languages it serves."""

    use_case: UseCase
    version: str
    source: Literal["package", "artifacts"]
    path: Path
    languages: tuple[str, ...]
    created_at: str = ""


Loader = Callable[[ModelRef], ServedEngine]


class ModelStore:
    """Thread-safe `(use_case, version) -> engine` store with lazy loading."""

    def __init__(self, loader: Loader | None = None, *, max_loaded: int = 4) -> None:
        self._loader = loader
        self._max_loaded = max_loaded
        self._lock = threading.RLock()
        self._refs: dict[str, dict[str, ModelRef]] = {}
        self._active: dict[str, str | None] = {}
        self._engines: OrderedDict[tuple[str, str], ServedEngine] = OrderedDict()
        self._errors: dict[str, str] = {}

    # -- registration -------------------------------------------------------------------

    def set_use_case(self, name: str, refs: dict[str, ModelRef], active: str | None) -> None:
        """Replace the known versions and the active version of one use case."""
        with self._lock:
            self._refs[name] = dict(refs)
            self._active[name] = active
            self._errors.pop(name, None)
            self._evict()

    def register(self, engine: ServedEngine, *, activate: bool = False) -> None:
        """Add an already-built engine (keyed by its use case name and version)."""
        name = engine.use_case.name
        with self._lock:
            self._refs.setdefault(name, {})
            self._engines[(name, engine.version)] = engine
            if activate or self._active.get(name) is None:
                self._active[name] = engine.version
            self._evict()

    def record_error(self, name: str, detail: str) -> None:
        with self._lock:
            self._errors[name] = detail

    # -- lookup -------------------------------------------------------------------------

    def use_cases(self) -> list[str]:
        with self._lock:
            return sorted(self._refs)

    def active_version(self, name: str) -> str | None:
        with self._lock:
            return self._active.get(name)

    def versions(self, name: str) -> list[str]:
        with self._lock:
            loaded = {v for uc, v in self._engines if uc == name}
            return sorted(set(self._refs.get(name, {})) | loaded)

    def ref(self, name: str, version: str) -> ModelRef | None:
        with self._lock:
            return self._refs.get(name, {}).get(version)

    def loaded(self, name: str) -> list[str]:
        with self._lock:
            return sorted(v for uc, v in self._engines if uc == name)

    def get(self, name: str, version: str | None = None) -> ServedEngine:
        """Return the engine for `name` at `version` (default: active), loading it if needed.

        Loads run under the store lock, so one version is never loaded twice concurrently.
        """
        with self._lock:
            if name not in self._refs:
                raise UnknownUseCaseError(f"unknown use case: {name}")
            target = version or self._active.get(name)
            if target is None:
                raise ModelUnavailableError(f"no model available for use case: {name}")
            key = (name, target)
            if key in self._engines:
                self._engines.move_to_end(key)
                return self._engines[key]
            ref = self._refs[name].get(target)
            if ref is None:
                raise UnknownModelVersionError(f"unknown model version for {name}: {target}")
            if self._loader is None:
                raise ModelUnavailableError(f"no loader configured for use case: {name}")
            engine = self._loader(ref)
            self._engines[key] = engine
            self._evict()
            return engine

    def statuses(self) -> dict[str, DependencyStatus]:
        """Readiness: ok when at least one use case serves its active version."""
        with self._lock:
            served = any((uc, v) in self._engines for uc, v in self._active.items() if v)
            result = {
                "inference": DependencyStatus(ok=True)
                if served
                else DependencyStatus(ok=False, detail="NoServableModel")
            }
            for name, detail in self._errors.items():
                result[f"inference:{name}"] = DependencyStatus(ok=False, detail=detail)
            return result

    def _evict(self) -> None:
        inactive = [k for k in self._engines if self._active.get(k[0]) != k[1]]
        while len(inactive) > self._max_loaded:
            self._engines.pop(inactive.pop(0))


# -- discovery ------------------------------------------------------------------------


def scan_models(settings: Settings, use_case: UseCase) -> dict[str, ModelRef]:
    """All servable versions of one use case; a package wins over artifacts of the same version."""
    refs: dict[str, ModelRef] = {}
    art_root = settings.artifacts_dir / use_case.name
    if art_root.is_dir():
        for version_dir in art_root.iterdir():
            if not version_dir.is_dir():
                continue
            langs = servable_languages(version_dir, list(use_case.languages))
            if langs:
                manifest = read_training_manifest(version_dir) or {}
                refs[version_dir.name] = ModelRef(
                    use_case=use_case,
                    version=version_dir.name,
                    source="artifacts",
                    path=version_dir,
                    languages=tuple(langs),
                    created_at=str(manifest.get("created_at", "")),
                )
    pkg_root = settings.packages_dir / use_case.name
    if pkg_root.is_dir():
        for pkg_dir in pkg_root.iterdir():
            if pkg_dir.is_dir() and (pkg_dir / "manifest.json").is_file():
                refs[pkg_dir.name] = ModelRef(
                    use_case=use_case,
                    version=pkg_dir.name,
                    source="package",
                    path=pkg_dir,
                    languages=tuple(use_case.languages),
                )
    return refs


def default_version(refs: dict[str, ModelRef]) -> str | None:
    """Newest package; otherwise the artifact version covering most languages, newest first."""
    packages = sorted(v for v, r in refs.items() if r.source == "package")
    if packages:
        return packages[-1]
    ranked = [(len(r.languages), r.created_at, v) for v, r in refs.items()]
    return max(ranked)[2] if ranked else None


def _active_version_from_db(db_engine: Engine | None, use_case_name: str) -> str | None:
    if db_engine is None:
        return None
    try:
        with Session(db_engine) as session:
            dep = get_active_deployment(session, use_case_name)
            return dep.model_version.version if dep is not None else None
    except SQLAlchemyError:
        return None


def resolve_active_version(
    settings: Settings,
    use_case_name: str,
    refs: dict[str, ModelRef],
    db_engine: Engine | None,
) -> str | None:
    """`MODEL_VERSIONS` pin, then registry deployment, then `default_version`."""
    pinned = settings.model_versions.get(use_case_name)
    if pinned:
        return pinned
    deployed = _active_version_from_db(db_engine, use_case_name)
    if deployed in refs:
        return deployed
    return default_version(refs)


def make_loader(
    settings: Settings,
    *,
    client: httpx.Client | None,
    detector: LanguageDetector | None = None,
) -> Loader:
    """Build engines from packages (verified) or development artifacts."""

    def load(ref: ModelRef) -> ServedEngine:
        if ref.use_case.is_document:
            if ref.source == "package":
                raise ModelUnavailableError("document use cases are served from artifacts only")
            return DocumentEngine.from_artifacts(
                ref.use_case,
                settings.artifacts_dir,
                version=ref.version,
                languages=list(ref.languages),  # type: ignore[arg-type]
                encoders=settings.encoders,
                detector=detector,
            )
        if ref.source == "package":
            engine = InferenceEngine.from_package(
                ref.path, client=client, duckling_url=settings.duckling_url, detector=detector
            )
            engine.version = ref.version
            return engine
        return InferenceEngine.from_artifacts(
            ref.use_case,
            settings.artifacts_dir,
            version=ref.version,
            artifact_version=ref.version,
            client=client,
            duckling_url=settings.duckling_url,
            detector=detector,
            languages=list(ref.languages),  # type: ignore[arg-type]
        )

    return load


def refresh_use_case(
    store: ModelStore,
    settings: Settings,
    use_case: UseCase,
    db_engine: Engine | None = None,
) -> None:
    """Rescan one use case and load its active version; failures are recorded, not raised."""
    refs = scan_models(settings, use_case)
    active = resolve_active_version(settings, use_case.name, refs, db_engine)
    store.set_use_case(use_case.name, refs, active)
    if active is None:
        return
    try:
        store.get(use_case.name)
    except Exception as exc:
        store.record_error(use_case.name, type(exc).__name__)


def load_model_store(
    settings: Settings,
    *,
    client: httpx.Client | None,
    detector: LanguageDetector | None = None,
    db_engine: Engine | None = None,
) -> tuple[ModelStore, dict[str, DependencyStatus]]:
    """Discover every use case and load its active version."""
    store = ModelStore(
        make_loader(settings, client=client, detector=detector),
        max_loaded=settings.max_loaded_versions,
    )
    use_cases, errors = discover_use_cases(settings.use_cases_dir)
    for use_case in use_cases.values():
        refresh_use_case(store, settings, use_case, db_engine)
    for name, detail in errors.items():
        store.record_error(name, detail.kind)
    return store, store.statuses()
