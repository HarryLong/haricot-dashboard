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

    # Public base URL of the fitness side; Strava's OAuth callback and webhook use it.
    fitness_base_url: str = ""
    app_timezone: str = "Europe/Zurich"

    # Nightly backup (app/backup.py): folder mounted from the host, pg_dump of the server's
    # major version (installed in the image from the PostgreSQL apt repository).
    backup_dir: str = "/backups"
    pg_dump_path: str = "/usr/lib/postgresql/16/bin/pg_dump"

    # Cloudflare Access token check on private endpoints (see app/auth.py).
    cf_access_team_domain: str = ""  # e.g. restless-silence-8d8d.cloudflareaccess.com
    # Application Audience (AUD) tag(s) of the Access application(s) protecting the app,
    # comma-separated when the hostnames sit in different Access applications.
    cf_access_aud: str = ""
    allowed_email: str = ""  # if set, the token's email must match
    # Dev only: accept requests that did not come through Cloudflare (no CF-Ray header),
    # i.e. from this machine via 127.0.0.1:8000. Never set on the Pi.
    allow_local_without_access: bool = False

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
