from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str
    author_hash_key: str
    device: str = "auto"
    model_dir: Path = ROOT / "var" / "models"
    user_agent: str = "review-analytics/0.2 (automated; honours robots.txt)"
    max_reviews_per_run: int = 5000

    @property
    def libpq_url(self) -> str:
        return self.database_url.replace("postgresql+psycopg://", "postgresql://")


@lru_cache
def settings() -> Settings:
    return Settings()
