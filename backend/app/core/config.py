from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment configuration. APP_ENV has no default, so a missing value fails closed."""

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"), env_ignore_empty=True, extra="ignore"
    )

    app_env: Literal["local", "test", "production"]
    database_url: SecretStr
    log_level: str = "INFO"
    public_origin: str | None = None
    client_origins: str = ""
    session_secret: SecretStr | None = None
    cognito_region: str | None = None
    cognito_user_pool_id: str | None = None
    cognito_client_id: str | None = None
    dev_auth_enabled: bool = False
    dev_auth_public_key: str | None = None
    session_cookie_name: str = "stallflow_session"
    cookie_samesite: Literal["lax", "none"] = "lax"
    session_ttl_min: int = 720
    invite_ttl_min: int = 4320
    exchange_limit_per_minute: int = 20
    solver_time_limit_s: float = 5.0
    worker_poll_seconds: float = 2.0

    @property
    def allowed_origins(self) -> set[str]:
        listed = self.client_origins.split(",") + [self.public_origin or ""]
        return {origin.strip().rstrip("/") for origin in listed if origin.strip()}

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @model_validator(mode="after")
    def refuse_unsafe_production(self) -> Self:
        if not self.is_production:
            return self
        problems = []
        if self.dev_auth_enabled or self.dev_auth_public_key:
            problems.append("DEV_AUTH_* must not be set")
        if not (self.public_origin or "").startswith("https://"):
            problems.append("PUBLIC_ORIGIN must be https")
        if not self.session_secret or len(self.session_secret.get_secret_value()) < 32:
            problems.append("SESSION_SECRET must be at least 32 characters")
        if not (self.cognito_region and self.cognito_user_pool_id and self.cognito_client_id):
            problems.append("COGNITO_REGION, COGNITO_USER_POOL_ID and COGNITO_CLIENT_ID required")
        if "*" in self.client_origins:
            problems.append("CLIENT_ORIGINS must list exact origins")
        if problems:
            raise ValueError("; ".join(problems))
        return self
