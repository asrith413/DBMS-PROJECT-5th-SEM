from functools import lru_cache

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Cybersecurity Incident Management System"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://cims:cims_password@127.0.0.1:5432/cims"
    mongodb_uri: str = "mongodb://127.0.0.1:27017"
    mongodb_database: str = "cims_logs"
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
            if "@" not in self.mongodb_uri:
                raise ValueError("Production MONGODB_URI must include authentication credentials.")
            if any(
                origin == "*" or "localhost" in origin or "127.0.0.1" in origin
                for origin in self.cors_origin_list
            ):
                raise ValueError("Production CORS_ORIGINS must not use wildcard or localhost origins.")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
