from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


# Local demo logins, like the cims:cims_password default below. Rejected in production.
DEMO_APP_LOGIN = ("cims_app_login", "cims_app_password")
DEMO_READONLY_LOGIN = ("cims_readonly_login", "cims_readonly_password")


class Settings(BaseSettings):
    app_name: str = "Cybersecurity Incident Management System"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://cims:cims_password@127.0.0.1:5432/cims"
    # DATABASE_URL is the schema owner (migrations and seeding). The API and the SQL
    # console use these restricted logins, derived from DATABASE_URL when unset.
    app_database_url: str | None = None
    readonly_database_url: str | None = None
    mongodb_uri: str = "mongodb://127.0.0.1:27017"
    mongodb_database: str = "cims_logs"
    outbox_poll_seconds: float = 10
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_minutes: int = 60 * 24 * 7
    auth_rate_limit_login_per_minute: int = 10
    auth_rate_limit_register_per_minute: int = 5
    cors_origins: str = "http://localhost:8501"

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("jwt_secret_key")
    @classmethod
    def validate_jwt_secret(cls, value: str) -> str:
        insecure_markers = (
            "change-me",
            "development-only",
            "generate-with",
            "generate_with",
            "placeholder",
            "replace-with",
        )
        if value != value.strip():
            raise ValueError("JWT_SECRET_KEY must not have leading or trailing whitespace.")
        if len(value) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 characters.")
        if len(set(value)) < 12 or any(marker in value.lower() for marker in insecure_markers):
            raise ValueError("JWT_SECRET_KEY must be a securely generated random value.")
        return value

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.environment.strip().lower() == "production":
            if "cims_password" in self.database_url:
                raise ValueError("Production DATABASE_URL must not use the default demo password.")
            if not self.app_database_url or not self.readonly_database_url:
                raise ValueError(
                    "Production requires explicit APP_DATABASE_URL and READONLY_DATABASE_URL."
                )
            logins = [
                make_url(url)
                for url in (self.database_url, self.app_database_url, self.readonly_database_url)
            ]
            if len({login.username for login in logins}) != len(logins):
                raise ValueError(
                    "Production owner, API and read-only database logins must be different roles."
                )
            if {login.password for login in logins} & {DEMO_APP_LOGIN[1], DEMO_READONLY_LOGIN[1]}:
                raise ValueError("Production database logins must not use the demo passwords.")
            if "@" not in self.mongodb_uri:
                raise ValueError("Production MONGODB_URI must include authentication credentials.")
            if any(
                origin == "*" or "localhost" in origin or "127.0.0.1" in origin
                for origin in self.cors_origin_list
            ):
                raise ValueError("Production CORS_ORIGINS must not use wildcard or localhost origins.")
        return self

    def _restricted_url(self, explicit: str | None, demo_login: tuple[str, str]) -> str:
        if explicit:
            return explicit
        url = make_url(self.database_url)
        if url.get_backend_name() != "postgresql":
            return self.database_url
        username, password = demo_login
        return url.set(username=username, password=password).render_as_string(
            hide_password=False
        )

    @property
    def runtime_database_url(self) -> str:
        return self._restricted_url(self.app_database_url, DEMO_APP_LOGIN)

    @property
    def console_database_url(self) -> str:
        return self._restricted_url(self.readonly_database_url, DEMO_READONLY_LOGIN)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
