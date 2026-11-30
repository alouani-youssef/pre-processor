from dataclasses import dataclass
import os
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True, slots=True)
class Settings:
    """Application configuration loaded from environment variables."""

    host: str
    port: int
    database_host: str
    database_port: int
    database_username: str
    database_password: str
    database_db: str
    duckling_url: str

    @property
    def database_url(self) -> str:
        """Build the SQLAlchemy PostgreSQL connection URL."""
        return (
            f"postgresql+psycopg2://{self.database_username}:{self.database_password}"
            f"@{self.database_host}:{self.database_port}/{self.database_db}"
        )


def load_settings() -> Settings:
    """Load and return application settings from the environment."""
    return Settings(
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "3000")),
        database_host=os.getenv("DATABASE_HOST", "localhost"),
        database_port=int(os.getenv("DATABASE_PORT", "5432")),
        database_username=os.getenv("DATABASE_USERNAME", "postgres"),
        database_password=os.getenv("DATABASE_PASSWORD", "postgres"),
        database_db=os.getenv("DATABASE_DB", "app_db"),
        duckling_url=os.getenv("DUCKLING_URL", "http://localhost:8000"),
    )


settings = load_settings()
