from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str
    author_hash_key: str
    capture_token: str = ""  # empty: the browser extension cannot send pages
    # Set on a public server: only someone with this key can make it collect or read uploads.
    # Empty, as on your own computer, means anyone who can reach the API may.
    owner_key: str = ""
    allowed_hosts: list[str] = ["127.0.0.1", "localhost"]
    device: str = "auto"
    model_dir: Path = ROOT / "var" / "models"
    user_agent: str = "review-analytics/0.2 (automated; honours robots.txt)"
    max_reviews_per_run: int = 5000

    @field_validator("author_hash_key")
    @classmethod
    def _secret(cls, value: str) -> str:
        if value in ("", "change-me"):
            raise ValueError(
                "Set AUTHOR_HASH_KEY to a long random value. With a known key, reviewers can be named."
            )
        return value

    @property
    def libpq_url(self) -> str:
        return self.database_url.replace("postgresql+psycopg://", "postgresql://")


@lru_cache
def settings() -> Settings:
    return Settings()
