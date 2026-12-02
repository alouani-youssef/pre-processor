import json
from pathlib import Path

import pytest

from app.core.contracts import UseCase
from app.inference import store as store_module
from app.inference.store import (
    ModelRef,
    ModelStore,
    ModelUnavailableError,
    UnknownModelVersionError,
    UnknownUseCaseError,
    default_version,
    load_model_store,
    scan_models,
)
from app.use_cases.loader import load_use_case
from settings import Settings

REPO_ROOT = Path(__file__).resolve().parents[3]
RESERVATION = load_use_case(REPO_ROOT / "uses_cases/reservation_management/def.yaml")


class FakeEngine:
    def __init__(self, use_case: UseCase, version: str) -> None:
        self.use_case = use_case
        self.version = version


def make_version(artifacts: Path, uc: str, version: str, langs: list[str], created: str) -> None:
    version_dir = artifacts / uc / version
    for lang in langs:
        (version_dir / "classifiers" / lang).mkdir(parents=True)
        (version_dir / "classifiers" / lang / "intent.joblib").write_bytes(b"")
        (version_dir / "slots" / lang / "model").mkdir(parents=True)
    (version_dir / "training.json").write_text(
        json.dumps({"languages": langs, "created_at": created}), encoding="utf-8"
    )


def make_use_case(root: Path, name: str, languages: list[str]) -> UseCase:
    folder = root / name
    folder.mkdir(parents=True)
    text = (REPO_ROOT / "uses_cases/reservation_management/def.yaml").read_text(encoding="utf-8")
    text = text.replace("name: reservation_management", f"name: {name}", 1)
    (folder / "def.yaml").write_text(text, encoding="utf-8")
    return load_use_case(folder / "def.yaml")


def ref(version: str, languages: tuple[str, ...] = ("en",)) -> ModelRef:
    return ModelRef(RESERVATION, version, "artifacts", Path(version), languages)


def counting_loader(calls: list[str]):  # type: ignore[no-untyped-def]
    def load(r: ModelRef) -> FakeEngine:
        calls.append(r.version)
        return FakeEngine(r.use_case, r.version)

    return load


# -- store ------------------------------------------------------------------------------


def test_lazy_load_once_and_lru_eviction_keeps_active() -> None:
    calls: list[str] = []
    store = ModelStore(counting_loader(calls), max_loaded=1)  # type: ignore[arg-type]
    name = RESERVATION.name
    store.set_use_case(name, {v: ref(v) for v in ("a", "b", "c")}, "a")

    assert store.get(name).version == "a"
    assert store.get(name, "b").version == "b"
    assert store.get(name, "b").version == "b"
    assert calls == ["a", "b"]
    store.get(name, "c")  # evicts b (only one inactive engine allowed), never a
    assert store.loaded(name) == ["a", "c"]
    assert store.versions(name) == ["a", "b", "c"]


def test_lookup_errors() -> None:
    store = ModelStore(counting_loader([]))  # type: ignore[arg-type]
    store.set_use_case("untrained", {}, None)
    store.set_use_case(RESERVATION.name, {"a": ref("a")}, "a")
    with pytest.raises(UnknownUseCaseError):
        store.get("missing")
    with pytest.raises(ModelUnavailableError):
        store.get("untrained")
    with pytest.raises(UnknownModelVersionError):
        store.get(RESERVATION.name, "zzz")


def test_statuses_ok_when_any_use_case_served() -> None:
    store = ModelStore(counting_loader([]))  # type: ignore[arg-type]
    store.set_use_case("untrained", {}, None)
    assert not store.statuses()["inference"].ok
    store.set_use_case(RESERVATION.name, {"a": ref("a")}, "a")
    store.get(RESERVATION.name)
    assert store.statuses()["inference"].ok
    assert "inference:untrained" not in store.statuses()


# -- discovery --------------------------------------------------------------------------


def test_scan_serves_partial_language_versions(tmp_path: Path) -> None:
    make_version(tmp_path, RESERVATION.name, "v1", ["en"], "2026-12-02T10:00:00+00:00")
    settings = Settings(artifacts_dir=tmp_path, packages_dir=tmp_path / "none")
    refs = scan_models(settings, RESERVATION)
    assert list(refs) == ["v1"] and refs["v1"].languages == ("en",)


def test_default_prefers_coverage_then_newest() -> None:
    refs = {
        "full": ModelRef(RESERVATION, "full", "artifacts", Path(), ("en", "fr"), "2026-12-01"),
        "partial": ModelRef(RESERVATION, "partial", "artifacts", Path(), ("en",), "2026-12-02"),
    }
    assert default_version(refs) == "full"
    assert default_version({}) is None


def test_load_model_store_serves_every_use_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_cases = tmp_path / "uses_cases"
    artifacts = tmp_path / "artifacts"
    make_use_case(use_cases, "alpha", ["en", "fr"])
    make_use_case(use_cases, "beta", ["en", "fr"])
    make_use_case(use_cases, "gamma", ["en", "fr"])  # never trained
    (use_cases / "wrong_folder").mkdir()
    (use_cases / "wrong_folder" / "def.yaml").write_text(
        (use_cases / "alpha" / "def.yaml").read_text(encoding="utf-8"), encoding="utf-8"
    )
    make_version(artifacts, "alpha", "a1", ["en", "fr"], "2026-12-01")
    make_version(artifacts, "beta", "b1", ["en"], "2026-12-01")
    make_version(artifacts, "beta", "b2", ["en"], "2026-12-02")

    calls: list[str] = []
    monkeypatch.setattr(store_module, "make_loader", lambda *a, **k: counting_loader(calls))
    settings = Settings(
        use_cases_dir=use_cases,
        artifacts_dir=artifacts,
        packages_dir=tmp_path / "packages",
        model_versions={"beta": "b1"},
    )
    store, statuses = load_model_store(settings, client=None)

    assert store.use_cases() == ["alpha", "beta", "gamma"]
    assert store.active_version("alpha") == "a1"
    assert store.active_version("beta") == "b1"  # pinned, although b2 is newer
    assert store.active_version("gamma") is None
    assert sorted(calls) == ["a1", "b1"]  # only active versions load at startup
    assert statuses["inference"].ok
    assert statuses["inference:wrong_folder"].detail == "UseCaseNameMismatchError"
