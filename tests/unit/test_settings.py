from pathlib import Path

import pytest
from pydantic import ValidationError

from settings import Settings, get_settings

ENV_VARS = [
    "HOST", "PORT", "DATABASE_HOST", "DATABASE_PORT", "DATABASE_USERNAME", "DATABASE_PASSWORD",
    "DATABASE_DB", "DUCKLING_URL", "DUCKLING_TIMEOUT_SECONDS", "USE_CASE_PATH", "DATASET_ROOT",
    "ARTIFACTS_DIR",
    "FASTTEXT_MODEL_PATH", "SPACY_MODELS", "LANGUAGE_THRESHOLD", "LANGUAGE_FLOOR",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def make() -> Settings:
    return Settings(_env_file=None)  # type: ignore[call-arg]


def test_defaults() -> None:
    s = make()
    assert s.port == 3000
    assert s.duckling_timeout_seconds == 5.0
    assert s.use_case_path == Path("uses_cases/reservation_management/def.yaml")
    assert s.dataset_root == Path("uses_cases/reservation_management")
    assert s.artifacts_dir == Path("artifacts")


def test_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PORT", "8080")
    monkeypatch.setenv("DATABASE_HOST", "db")
    monkeypatch.setenv("DUCKLING_URL", "http://duck:8000")
    monkeypatch.setenv("DATASET_ROOT", "data/reservation")
    s = make()
    assert (s.port, s.database_host, s.duckling_url) == (8080, "db", "http://duck:8000")
    assert s.dataset_root == Path("data/reservation")


def test_database_url_uses_psycopg3() -> None:
    assert make().database_url.drivername == "postgresql+psycopg"


def test_database_url_escapes_special_characters(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_PASSWORD", "p@ss:w/rd%1")
    url = make().database_url
    assert url.password == "p@ss:w/rd%1"
    assert "p%40ss%3Aw%2Frd%251" in url.render_as_string(hide_password=False)


def test_password_hidden_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_PASSWORD", "p@ss-secret")
    assert "p@ss-secret" not in repr(make())


def test_rejects_non_positive_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DUCKLING_TIMEOUT_SECONDS", "0")
    with pytest.raises(ValidationError):
        make()


def test_get_settings_is_cached() -> None:
    assert get_settings() is get_settings()


def test_language_model_defaults() -> None:
    s = make()
    assert s.fasttext_model_path == Path("models/lid.176.ftz")
    assert s.spacy_models == {"en": "en_core_web_md", "fr": "fr_core_news_md"}


def test_language_models_installed() -> None:
    """The pinned models are present: run `uv sync` and the download in the README if not."""
    import importlib.util

    s = make()
    assert s.fasttext_model_path.is_file()
    for package in s.spacy_models.values():
        assert importlib.util.find_spec(package) is not None, package


def test_language_threshold_defaults() -> None:
    s = make()
    assert (s.language_threshold, s.language_floor) == (0.80, 0.30)


@pytest.mark.parametrize("name", ["LANGUAGE_THRESHOLD", "LANGUAGE_FLOOR"])
@pytest.mark.parametrize("value", ["0", "1.5"])
def test_rejects_language_threshold_out_of_range(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        make()


def test_settings_default_encoders() -> None:
    assert make().encoders == {
        "en": Path("models/encoders/bge-large-en-v1.5"),
        "fr": Path("models/encoders/multilingual-e5-small"),
    }
