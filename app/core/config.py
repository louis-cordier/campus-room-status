from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    # Application
    app_name: str = "Campus Room Status API"
    app_version: str = "1.0.0"
    app_env: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "*"

    # Data source mode
    use_mock_data: bool = True

    # Google Workspace configuration
    google_service_account_file: str = "./credentials/service-account.json"
    google_delegated_admin_email: str = ""
    google_customer_id: str = "my_customer"

    # Cache TTL configuration (seconds)
    cache_structures_ttl_seconds: int = 3600
    cache_events_ttl_seconds: int = 180

    # Business rules
    upcoming_threshold_minutes: int = 30

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
