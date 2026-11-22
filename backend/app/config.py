"""Application settings, read from environment variables (see .env.example)."""

from functools import lru_cache

from pydantic_settings import BaseSettings
from sqlalchemy import URL


class Settings(BaseSettings):
    postgres_user: str = "glucose"
    postgres_password: str
    postgres_db: str = "glucose"
    postgres_host: str = "db"
    postgres_port: int = 5432

    ns_api_secret: str = ""
    strava_client_id: str = ""
    strava_client_secret: str = ""
    strava_verify_token: str = ""
    app_encryption_key: str = ""

    public_base_url: str = ""
    app_timezone: str = "Europe/Zurich"

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
