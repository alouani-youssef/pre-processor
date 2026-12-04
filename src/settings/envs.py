from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    """Application configuration loaded from environment variables (and `.env`)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    host: str = "0.0.0.0"
    port: int = 3000

    database_host: str = "localhost"
    database_port: int = 5432
    database_username: str = "postgres"
    database_password: SecretStr = SecretStr("postgres")
    database_db: str = "app_db"

    duckling_url: str = "http://localhost:8000"
    duckling_timeout_seconds: float = Field(default=5.0, gt=0)

    use_case_path: Path = Path("uses_cases/reservation_management/def.yaml")
    use_cases_dir: Path = Path("uses_cases")
    artifacts_dir: Path = Path("artifacts")
    ui_dist_dir: Path = Path("ui/dist")
    packages_dir: Path = Path("packages")
    # Per-use-case version pins, e.g. MODEL_VERSIONS='{"reservation_management": "v1.0.0"}'.
    model_versions: dict[str, str] = {}
    # Inactive (non-default) versions kept loaded at once, least recently used evicted.
    max_loaded_versions: int = Field(default=4, ge=0)

    fasttext_model_path: Path = Path("models/lid.176.ftz")
    spacy_models: dict[str, str] = {"en": "en_core_web_md", "fr": "fr_core_news_md"}
    # Sentence encoders per language (document use cases), local folders only.
    encoders: dict[str, Path] = {
        "en": Path("models/encoders/bge-small-en-v1.5"),
        "fr": Path("models/encoders/multilingual-e5-small"),
    }
    language_threshold: float = Field(default=0.80, gt=0, le=1)
    language_floor: float = Field(default=0.30, gt=0, le=1)

    @property
    def database_url(self) -> URL:
        """SQLAlchemy URL for PostgreSQL via psycopg 3; credentials are escaped by URL.create."""
        return URL.create(
            "postgresql+psycopg",
            username=self.database_username,
            password=self.database_password.get_secret_value(),
            host=self.database_host,
            port=self.database_port,
            database=self.database_db,
        )


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings, loaded once."""
    return Settings()
