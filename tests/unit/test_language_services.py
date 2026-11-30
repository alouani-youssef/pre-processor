from pathlib import Path

from app.language_services import load_language_services
from app.readiness import DependencyStatus
from settings import Settings


def settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg, arg-type]


def test_loads_real_models(fasttext_model_path: Path) -> None:
    services = load_language_services(settings(fasttext_model_path=fasttext_model_path))
    assert services.detector is not None and services.processor is not None
    assert all(status.ok for status in services.statuses.values())
    assert services.detector.detect("I would like to book a table").language == "en"


def test_missing_fasttext_model_is_reported(tmp_path: Path) -> None:
    services = load_language_services(settings(fasttext_model_path=tmp_path / "nope.ftz"))
    assert services.detector is None
    status = services.statuses["fasttext_model"]
    assert (status.ok, status.detail) == (False, "FileNotFoundError")
    assert str(tmp_path) not in (status.detail or "")


def test_unknown_spacy_model_is_reported(fasttext_model_path: Path) -> None:
    services = load_language_services(
        settings(
            fasttext_model_path=fasttext_model_path,
            spacy_models={"en": "xx_missing", "fr": "fr_core_news_md"},
        )
    )
    assert services.processor is None
    status = services.statuses["spacy_models"]
    assert (status.ok, status.detail) == (False, "OSError")
    assert services.detector is not None


def test_supported_language_without_spacy_model_is_reported(fasttext_model_path: Path) -> None:
    services = load_language_services(
        settings(fasttext_model_path=fasttext_model_path, spacy_models={"en": "en_core_web_md"})
    )
    assert services.processor is None
    assert services.statuses["spacy_models"] == DependencyStatus(
        ok=False, detail="no model for: fr"
    )
