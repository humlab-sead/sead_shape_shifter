"""Application configuration."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Import version from package
from backend.app import __version__

# pylint: disable=invalid-name

DEFAULT_APPLICATION_ROOT: Path = Path(os.getenv("SHAPE_SHIFTER_APPLICATION_ROOT", Path.cwd())).resolve()

DEFAULT_ENV_FILE: Path = Path(os.getenv("SHAPE_SHIFTER_ENV_FILE", DEFAULT_APPLICATION_ROOT / ".env")).resolve()


class Settings(BaseSettings):
    """Application settings."""

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        env_prefix="SHAPE_SHIFTER_",
    )
    APPLICATION_ROOT: Path = DEFAULT_APPLICATION_ROOT
    APPLICATION_NAME: str = "Shape Shifter Project Editor"
    VERSION: str = __version__
    ENVIRONMENT: Literal["development", "production", "test"] = "development"
    API_V1_PREFIX: str = "/api/v1"

    # Reverse-proxy authentication
    # Enable this in deployments where nginx authenticates the user and forwards the verified identity.
    TRUSTED_PROXY_AUTH_ENABLED: bool = False
    TRUSTED_PROXY_AUTH_HEADER: str = "X-Authenticated-User"
    TRUSTED_PROXY_GROUPS_ENABLED: bool = False
    TRUSTED_PROXY_GROUPS_HEADER: str = "X-Authenticated-Groups"
    # File with the secret that the proxy sends. The path is not secret. Keep the file outside APPLICATION_ROOT.
    TRUSTED_PROXY_SECRET_FILE: Path = Path("/run/secrets/shape-shifter-proxy-secret")
    DEVELOPMENT_PRINCIPAL_ID: str | None = None

    # Authorization storage and bootstrap
    AUTHORIZATION_DATABASE_PATH: Path = Path("state/authorization.sqlite3")
    AUTHORIZATION_BOOTSTRAP_ADMIN_PRINCIPALS: list[str] = []
    AUTHORIZATION_ALLOW_AUTHENTICATED_EVERYONE: bool = False
    AUTHORIZATION_DEV_BOOTSTRAP_HINT_ENABLED: bool = False
    AUTHORIZATION_MEMBERSHIP_LOOKUP_URL: str | None = None
    AUTHORIZATION_MEMBERSHIP_PROVIDER: str = "trusted-membership-provider"
    AUTHORIZATION_MEMBERSHIP_LOOKUP_TIMEOUT_SECONDS: float = 5.0

    # Optional database driver startup
    UCANACCESS_JVM_STARTUP_ENABLED: bool = True

    # CORS
    ALLOWED_ORIGINS: list[str] = [
        "http://localhost:5173",  # Vite dev server
        "http://localhost:3000",  # Alternative frontend port
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
    ]

    # Remote origins must be explicitly configured for the deployment.
    ALLOWED_ORIGIN_REGEX: str | None = None

    # File paths
    PROJECTS_DIR: Path = Path("projects")

    # Shared data paths for project portability (converted to absolute in model_post_init)
    GLOBAL_DATA_DIR: Path = Path("shared/shared-data")
    GLOBAL_DATA_SOURCE_DIR: Path = Path("shared/data-sources")
    GLOBAL_DATA_PROVIDER_DIR: Path = Path("shared/data-providers")
    GLOBAL_TARGET_MODEL_DIR: Path = Path("shared/target-models")

    # Logging configuration
    LOG_DIR: Path = Path("logs")
    LOG_LEVEL: str = "INFO"
    LOG_FILE_ENABLED: bool = True
    LOG_CONSOLE_ENABLED: bool = True
    LOG_ROTATION: str = "10 MB"
    LOG_RETENTION: str = "30 days"
    LOG_COMPRESSION: str = "zip"
    LOG_FILTER_FRAMEWORK_FRAMES: bool = True
    LOG_CONFIGURE_ON_STARTUP_ENABLED: bool = True

    # Services
    RECONCILIATION_SERVICE_URL: str = "http://localhost:8000"
    SIMS_SERVICE_URL: str = "http://localhost:8000"  # sead_authority_service base URL for /identity endpoints
    # Token that identifies Shape Shifter to sead_authority_service, for reconciliation and /identity. Not the registration token below.
    AUTHORITY_SERVICE_TOKEN: SecretStr | None = None
    SIMS_CONTRACT_CALLER: str = "shape-shifter"  # X-SIMS-Caller for provider-scope contract registration
    SIMS_CONTRACT_REGISTRATION_TOKEN: str | None = None  # X-SIMS-Caller-Token; unset keeps registration closed
    LINK_TRIAL_MAX_OUTPUT_ROWS: int = Field(default=1_000_000, ge=1)
    LINK_EXPERIMENT_MAX_MEMORY_MB: int = Field(default=100, ge=1)
    # Maximum affected source rows browsable in one Link Troubleshooter result set.
    LINK_TROUBLESHOOT_BROWSE_ROW_CAP: int = Field(default=25_000, ge=1, le=25_000)

    # AI Project Advisor. The Advisor is off until both the URL and the model are set.
    ADVISOR_BASE_URL: str | None = None  # OpenAI-compatible endpoint, including the version path, such as http://host:port/v1
    ADVISOR_MODEL: str | None = None
    ADVISOR_API_KEY: SecretStr | None = None
    ADVISOR_REASONING_EFFORT: Literal["none", "low", "medium", "high", "max"] = "low"
    ADVISOR_MAX_CONCURRENT_QUESTIONS: int = Field(default=2, ge=1)
    ADVISOR_TIMEOUT_SECONDS: int = Field(default=180, ge=1)

    # Data source policy
    DATA_SOURCE_ALLOWED_ENV_VAR_PREFIXES: str = Field(default="SEAD_,SHAPE_SHIFTER_")

    # Environment variables the directive resolver may expand in project and
    # data-source configuration. Names outside this list resolve to empty, so a
    # stored or request-supplied ${SECRET} cannot leak its value through preview.
    RESOLVER_ALLOWED_ENV_VARS: str = (
        "APPLICATION_ROOT,GLOBAL_DATA_DIR,GLOBAL_DATA_SOURCE_DIR,GLOBAL_TARGET_MODEL_DIR,"
        "SEAD_HOST,SEAD_PORT,SEAD_DBNAME,SEAD_USER,BUGS_CEP_MDB_FILE"
    )

    # Suggestions
    ENABLE_FK_SUGGESTIONS: bool = False

    # Ingester configuration
    INGESTER_PATHS: list[str] = ["ingesters"]
    ENABLED_INGESTERS: list[str] | None = None  # None = all discovered ingesters
    INGEST_TARGET_HOST: str | None = None
    INGEST_TARGET_PORT: int = Field(default=5432, ge=1, le=65535)
    INGEST_TARGET_DBNAME: str | None = None
    INGEST_TARGET_USER: str | None = None
    # Schema that the inline_staging deploy strategy writes to. Target checks during generation read `public`.
    INGEST_STAGING_TARGET_SCHEMA: str | None = None
    INGEST_OUTPUT_DIR: Path | None = None

    MATERIALIZATION_INLINE_THRESHOLD: int = 20  # Rows below which data is stored inline in YAML

    @field_validator("INGEST_OUTPUT_DIR", mode="before")
    @classmethod
    def blank_ingest_output_dir_is_unset(cls, value: Any) -> Any:
        """Treat an empty output directory setting as unconfigured."""
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def validate_production_authentication(self) -> "Settings":
        """Require trusted-proxy authentication for production settings."""
        if self.ENVIRONMENT == "production" and not self.TRUSTED_PROXY_AUTH_ENABLED:
            raise ValueError("TRUSTED_PROXY_AUTH_ENABLED must be true in production")
        if self.ENVIRONMENT == "production" and self.DEVELOPMENT_PRINCIPAL_ID:
            raise ValueError("DEVELOPMENT_PRINCIPAL_ID is only allowed in development and test")
        if self.TRUSTED_PROXY_GROUPS_ENABLED and not self.TRUSTED_PROXY_AUTH_ENABLED:
            raise ValueError("TRUSTED_PROXY_GROUPS_ENABLED requires TRUSTED_PROXY_AUTH_ENABLED")
        if self.ENVIRONMENT == "production" and not any(
            principal_id.strip() for principal_id in self.AUTHORIZATION_BOOTSTRAP_ADMIN_PRINCIPALS
        ):
            raise ValueError("AUTHORIZATION_BOOTSTRAP_ADMIN_PRINCIPALS must include at least one administrator in production")
        return self

    @model_validator(mode="after")
    def resolve_paths(self) -> "Settings":
        """Resolve relative paths against APPLICATION_ROOT and ensure directories exist."""

        self.APPLICATION_ROOT = self.APPLICATION_ROOT.resolve()

        self.PROJECTS_DIR = self._resolve_under_root(self.PROJECTS_DIR)
        self.LOG_DIR = self._resolve_under_root(self.LOG_DIR)
        self.GLOBAL_DATA_DIR = self._resolve_under_root(self.GLOBAL_DATA_DIR)
        self.GLOBAL_DATA_SOURCE_DIR = self._resolve_under_root(self.GLOBAL_DATA_SOURCE_DIR)
        self.GLOBAL_DATA_PROVIDER_DIR = self._resolve_under_root(self.GLOBAL_DATA_PROVIDER_DIR)
        self.GLOBAL_TARGET_MODEL_DIR = self._resolve_under_root(self.GLOBAL_TARGET_MODEL_DIR)
        self.AUTHORIZATION_DATABASE_PATH = self._resolve_under_root(self.AUTHORIZATION_DATABASE_PATH)
        if self.INGEST_OUTPUT_DIR is not None:
            self.INGEST_OUTPUT_DIR = self._resolve_under_root(self.INGEST_OUTPUT_DIR)

        protected_directories = (
            self.PROJECTS_DIR,
            self.LOG_DIR,
            self.GLOBAL_DATA_DIR,
            self.GLOBAL_DATA_SOURCE_DIR,
            self.GLOBAL_DATA_PROVIDER_DIR,
            self.GLOBAL_TARGET_MODEL_DIR,
        )
        if any(self.AUTHORIZATION_DATABASE_PATH.is_relative_to(directory) for directory in protected_directories):
            raise ValueError(
                "AUTHORIZATION_DATABASE_PATH must be outside the project, log, shared-data, "
                "data-source, data-provider, and target-model directories"
            )
        self.AUTHORIZATION_DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

        for path in (
            self.PROJECTS_DIR,
            self.LOG_DIR,
            self.GLOBAL_DATA_DIR,
            self.GLOBAL_DATA_SOURCE_DIR,
            self.GLOBAL_DATA_PROVIDER_DIR,
            self.GLOBAL_TARGET_MODEL_DIR,
        ):
            path.mkdir(parents=True, exist_ok=True)

        return self

    @model_validator(mode="after")
    def export_resolver_directory_vars(self) -> "Settings":
        """Publish resolver-approved directory settings to the process environment.

        The Core directive resolver expands ``${GLOBAL_DATA_SOURCE_DIR}`` and similar
        variables from ``os.environ``, while pydantic-settings reads ``.env`` without
        exporting it. Without this step a directory configured only in ``.env`` or left
        at its default expands to an empty string, turning directives such as
        ``@include: ${GLOBAL_DATA_SOURCE_DIR}/sead-options.yml`` into a root-absolute
        path that fails containment with a confusing error. Exporting the effective
        values keeps both readers in agreement and stops startup when an approved
        directory variable would expand to an empty value.
        """
        exports = {
            "APPLICATION_ROOT": self.APPLICATION_ROOT,
            "GLOBAL_DATA_DIR": self.GLOBAL_DATA_DIR,
            "GLOBAL_DATA_SOURCE_DIR": self.GLOBAL_DATA_SOURCE_DIR,
            "GLOBAL_TARGET_MODEL_DIR": self.GLOBAL_TARGET_MODEL_DIR,
        }
        for name, value in exports.items():
            if not str(value).strip():
                raise ValueError(f"{name} must not be empty; project directives expand it as ${{{name}}}")
            os.environ[name] = str(value)
        return self

    def _resolve_under_root(self, value: Path) -> Path:
        """Resolve a path against the repository root when it is relative."""
        path = Path(value)
        if path.is_absolute():
            return path
        return (self.APPLICATION_ROOT / path).resolve()

    @property
    def env_prefix(self) -> str:
        """Get full environment variable name with prefix."""
        return self.model_config.get("env_prefix", "")

    @property
    def env_file(self) -> str:
        """Get full environment variable name with prefix."""
        return str(self.model_config.get("env_file", ""))

    @property
    def projects_root(self) -> Path:
        """Get projects root directory path."""
        return self.PROJECTS_DIR

    @property
    def application_root(self) -> Path:
        """Get application root directory path."""
        return self.APPLICATION_ROOT

    @property
    def global_data_dir(self) -> Path:
        """Get global data directory path."""
        return self.GLOBAL_DATA_DIR

    @property
    def global_data_source_dir(self) -> Path:
        """Get global data source directory path."""
        return self.GLOBAL_DATA_SOURCE_DIR

    @property
    def global_data_provider_dir(self) -> Path:
        """Get the curated data provider registry directory path."""
        return self.GLOBAL_DATA_PROVIDER_DIR

    @property
    def global_target_model_dir(self) -> Path:
        """Get the shared target model directory path."""
        return self.GLOBAL_TARGET_MODEL_DIR

    @property
    def env_opts(self) -> dict[str, Any]:
        """Get environment options."""
        return {
            "env_file": self.env_file,
            "env_prefix": self.env_prefix,
            "runtime_root": str(self.APPLICATION_ROOT),
            "application_root_env_var": "APPLICATION_ROOT",
            "allowed_vars": self.resolver_allowed_env_vars,
        }

    @property
    def resolver_allowed_env_vars(self) -> frozenset[str]:
        """Return the set of environment variable names the resolver may expand."""
        return frozenset(name.strip() for name in self.RESOLVER_ALLOWED_ENV_VARS.split(",") if name.strip())

    @property
    def authority_service_token(self) -> str | None:
        """Return the Authority Service token, or None when it is unset or blank."""
        token: str = self.AUTHORITY_SERVICE_TOKEN.get_secret_value().strip() if self.AUTHORITY_SERVICE_TOKEN else ""
        return token or None

    @property
    def advisor_enabled(self) -> bool:
        """Return whether both the Advisor's model URL and model name are set and not blank."""
        return all(value and value.strip() for value in (self.ADVISOR_BASE_URL, self.ADVISOR_MODEL))

    @property
    def advisor_api_key(self) -> str | None:
        """Return the key for the Advisor's model server, or None when it is unset or blank."""
        key: str = self.ADVISOR_API_KEY.get_secret_value().strip() if self.ADVISOR_API_KEY else ""
        return key or None

    @property
    def reconciliation_service_url(self) -> str:
        """Get reconciliation service URL."""
        return self.RECONCILIATION_SERVICE_URL

    def enable_fk_suggestions(self) -> None:
        """Check if foreign key suggestions are enabled."""
        self.ENABLE_FK_SUGGESTIONS = True

    def disable_fk_suggestions(self) -> None:
        """Disable foreign key suggestions."""
        self.ENABLE_FK_SUGGESTIONS = False


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


settings: Settings = get_settings()
