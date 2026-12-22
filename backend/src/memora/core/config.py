import base64
import binascii
from functools import lru_cache
from ipaddress import ip_address
from typing import Literal, Self
from urllib.parse import urlparse
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

Environment = Literal["local", "development", "staging", "production"]

LOCAL_DATABASE_URL = "postgresql+psycopg://memora:change-for-local-only@127.0.0.1:5432/memora"
LOCAL_DATABASE_HOSTS = frozenset(
    {"localhost", "127.0.0.1", "::1", "postgres", "host.docker.internal"}
)


def is_local_database_host(host: str) -> bool:
    normalized = host.rstrip(".").lower()
    if normalized in LOCAL_DATABASE_HOSTS:
        return True
    try:
        address = ip_address(normalized)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    return address.is_loopback or address.is_unspecified or bool(mapped and mapped.is_loopback)


class ExtractionRoute(BaseModel):
    """One operator-reviewed model/provider pair. No wildcard or automatic routing."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    model: str = Field(pattern=r"^[a-z0-9_-]+/[a-zA-Z0-9_.-]+$", max_length=64)
    provider: str = Field(pattern=r"^[a-z0-9-]+$", max_length=48)
    provider_name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._-]*$", max_length=48)
    allow_pdf: bool = False
    allow_images: bool = False
    privacy_review: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]+$", max_length=64)

    @model_validator(mode="after")
    def fixed_model(self) -> Self:
        if self.model.lower().startswith("openrouter/") or self.model.lower().endswith(
            ("/auto", "/free", "/latest", "-latest")
        ):
            raise ValueError("A fixed model is required")
        return self


class GradingRoute(ExtractionRoute):
    """Separate text-only approval for private answers."""

    allow_pdf: Literal[False] = False
    allow_images: Literal[False] = False


class LangSmithTraceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    workspace_id: UUID
    project_id: UUID
    agent_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
    region: Literal["us", "eu"] = "us"
    retention_days: int = Field(gt=0)
    approval_ref: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")

    @model_validator(mode="after")
    def verify_base_retention(self) -> Self:
        if self.agent_id and self.retention_days != 14:
            raise ValueError("LangSmith agent export requires the approved 14-day base tier")
        return self


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_prefix="MEMORA_",
        extra="ignore",
        hide_input_in_errors=True,
    )

    environment: Environment = "local"
    log_level: str = "INFO"
    database_url: str | None = Field(default=None, repr=False)
    supabase_url: str | None = None
    supabase_publishable_key: SecretStr | None = Field(default=None, repr=False)
    supabase_service_role_key: SecretStr | None = Field(default=None, repr=False)
    recent_auth_window_seconds: int = Field(default=600, ge=60, le=3600)
    default_timezone: str = "Asia/Colombo"
    default_locale: str = "en-LK"
    device_encryption_key: SecretStr | None = Field(default=None, repr=False)
    device_fingerprint_key: SecretStr | None = Field(default=None, repr=False)
    consent_terms_version: str | None = None
    consent_privacy_version: str | None = None
    consent_material_processing_version: str | None = None
    consent_model_processing_version: str | None = None
    consent_notifications_version: str | None = None

    # Push notification provider allowlist (T19). ``logging`` records dispatches
    # without external calls and is the safe default for local and CI. ``fcm``
    # requires the project id and a service-account key JSON, both provided via
    # environment only and never logged.
    notification_provider: Literal["logging", "fcm"] = "logging"
    fcm_project_id: str | None = None
    fcm_service_account_json: SecretStr | None = Field(default=None, repr=False)
    fcm_service_account_file: str | None = Field(default=None, repr=False)

    ingestion_encryption_key: SecretStr | None = Field(default=None, repr=False)
    embedding_endpoint_url: str = ""
    embedding_allowed_hosts: str = ""
    embedding_model_key: str = ""
    embedding_api_token: SecretStr | None = Field(default=None, repr=False)

    @field_validator(
        "ingestion_encryption_key",
        "supabase_service_role_key",
        "embedding_api_token",
        mode="before",
    )
    @classmethod
    def empty_optional_secret(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    extraction_provider: Literal["deterministic", "openrouter"] = "deterministic"
    openrouter_api_key: SecretStr | None = Field(default=None, repr=False)
    openrouter_model: str | None = None
    openrouter_extraction_route: ExtractionRoute | None = None
    openrouter_timeout_seconds: int = Field(default=60, ge=5, le=90)
    upload_max_files: int = Field(default=5, ge=1, le=20)
    upload_max_bytes: int = Field(default=25 * 1024 * 1024, ge=1024)
    upload_grant_ttl_seconds: int = Field(default=900, ge=60, le=86400)
    ingestion_expiry_hours: int = Field(default=72, ge=1, le=720)
    verification_expiry_hours: int = Field(default=72, ge=1, le=720)
    object_storage_provider: Literal["memory", "s3"] = "memory"
    object_storage_endpoint: str | None = None
    object_storage_region: str = "us-east-1"
    object_storage_bucket: str | None = None
    object_storage_access_key: SecretStr | None = Field(default=None, repr=False)
    object_storage_secret_key: SecretStr | None = Field(default=None, repr=False)

    # Security and resilience controls (T23).
    rate_limit_enabled: bool = True
    cors_allowed_origins: list[str] = Field(default_factory=list)
    ai_extraction_enabled: bool = True
    ai_short_answer_enabled: bool = False
    openrouter_grading_route: GradingRoute | None = None
    notifications_enabled: bool = True
    ai_daily_token_budget: int = Field(default=2_000_000, ge=1000)
    langsmith_trace: LangSmithTraceSettings | None = None
    langsmith_api_key: SecretStr | None = Field(default=None, repr=False)

    @model_validator(mode="after")
    def validate_langsmith_credentials(self) -> Self:
        if self.langsmith_trace and (
            not self.langsmith_api_key or not self.langsmith_api_key.get_secret_value().strip()
        ):
            raise ValueError("MEMORA_LANGSMITH_API_KEY is required for LangSmith export")
        return self

    @model_validator(mode="after")
    def validate_environment_boundaries(self) -> Self:
        database_url = (self.database_url or "").strip()
        if not database_url:
            if self.environment != "local":
                raise ValueError(
                    "MEMORA_DATABASE_URL is required when MEMORA_ENVIRONMENT is not local"
                )
            database_url = LOCAL_DATABASE_URL

        try:
            parsed = make_url(database_url)
        except Exception as exc:
            raise ValueError("MEMORA_DATABASE_URL must be a valid PostgreSQL URL") from exc

        if parsed.drivername != "postgresql+psycopg":
            raise ValueError(
                "MEMORA_DATABASE_URL must use the psycopg driver (postgresql+psycopg://)"
            )

        if self.environment in {"staging", "production"}:
            if not parsed.host or is_local_database_host(parsed.host):
                raise ValueError(
                    "MEMORA_DATABASE_URL must use a managed, non-local host "
                    "in staging and production"
                )
            if not parsed.database:
                raise ValueError(
                    "MEMORA_DATABASE_URL must include a database name in staging and production"
                )

        self.database_url = database_url

        if self.supabase_url is not None:
            self.supabase_url = self.supabase_url.strip().rstrip("/")
            if self.supabase_url:
                parsed_supabase = urlparse(self.supabase_url)
                if parsed_supabase.scheme != "https" or not parsed_supabase.netloc:
                    raise ValueError("MEMORA_SUPABASE_URL must be an HTTPS URL")

        if self.environment in {"staging", "production"}:
            required = {
                "MEMORA_SUPABASE_URL": self.supabase_url,
                "MEMORA_SUPABASE_PUBLISHABLE_KEY": self.supabase_publishable_key,
                "MEMORA_SUPABASE_SERVICE_ROLE_KEY": self.supabase_service_role_key,
                "MEMORA_DEVICE_ENCRYPTION_KEY": self.device_encryption_key,
                "MEMORA_DEVICE_FINGERPRINT_KEY": self.device_fingerprint_key,
                "MEMORA_CONSENT_TERMS_VERSION": self.consent_terms_version,
                "MEMORA_CONSENT_PRIVACY_VERSION": self.consent_privacy_version,
                "MEMORA_CONSENT_MATERIAL_PROCESSING_VERSION": (
                    self.consent_material_processing_version
                ),
                "MEMORA_CONSENT_MODEL_PROCESSING_VERSION": (self.consent_model_processing_version),
                "MEMORA_CONSENT_NOTIFICATIONS_VERSION": self.consent_notifications_version,
            }
            missing = [
                name
                for name, value in required.items()
                if value is None
                or (isinstance(value, SecretStr) and not value.get_secret_value().strip())
                or (isinstance(value, str) and not value.strip())
            ]
            if missing:
                raise ValueError(f"Missing required identity settings: {', '.join(missing)}")
            for name, value in (
                ("MEMORA_DEVICE_ENCRYPTION_KEY", self.device_encryption_key),
                ("MEMORA_DEVICE_FINGERPRINT_KEY", self.device_fingerprint_key),
            ):
                try:
                    decoded = base64.b64decode(value.get_secret_value(), validate=True)  # type: ignore[union-attr]
                except (binascii.Error, ValueError) as exc:
                    raise ValueError(f"{name} must be valid base64") from exc
                if len(decoded) != 32:
                    raise ValueError(f"{name} must decode to exactly 32 bytes")
            unapproved = [
                name
                for name, version in (
                    ("MEMORA_CONSENT_TERMS_VERSION", self.consent_terms_version),
                    ("MEMORA_CONSENT_PRIVACY_VERSION", self.consent_privacy_version),
                    (
                        "MEMORA_CONSENT_MATERIAL_PROCESSING_VERSION",
                        self.consent_material_processing_version,
                    ),
                    (
                        "MEMORA_CONSENT_MODEL_PROCESSING_VERSION",
                        self.consent_model_processing_version,
                    ),
                    (
                        "MEMORA_CONSENT_NOTIFICATIONS_VERSION",
                        self.consent_notifications_version,
                    ),
                )
                if version and version.startswith("unapproved-")
            ]
            if unapproved:
                raise ValueError(f"Unapproved consent policy versions: {', '.join(unapproved)}")
            if self.object_storage_provider != "s3":
                raise ValueError(
                    "MEMORA_OBJECT_STORAGE_PROVIDER must be s3 in staging and production"
                )
            storage_required = {
                "MEMORA_OBJECT_STORAGE_ENDPOINT": self.object_storage_endpoint,
                "MEMORA_OBJECT_STORAGE_BUCKET": self.object_storage_bucket,
                "MEMORA_OBJECT_STORAGE_ACCESS_KEY": self.object_storage_access_key,
                "MEMORA_OBJECT_STORAGE_SECRET_KEY": self.object_storage_secret_key,
            }
            storage_missing = [
                name
                for name, value in storage_required.items()
                if value is None
                or (isinstance(value, SecretStr) and not value.get_secret_value().strip())
                or (isinstance(value, str) and not value.strip())
            ]
            if storage_missing:
                raise ValueError(
                    f"Missing required object storage settings: {', '.join(storage_missing)}"
                )

        if (
            self.environment in {"staging", "production"}
            and self.ingestion_encryption_key is not None
        ):
            try:
                decoded_ing = base64.b64decode(
                    self.ingestion_encryption_key.get_secret_value(), validate=True
                )
            except (binascii.Error, ValueError) as exc:
                raise ValueError("MEMORA_INGESTION_ENCRYPTION_KEY must be valid base64") from exc
            if len(decoded_ing) != 32:
                raise ValueError("MEMORA_INGESTION_ENCRYPTION_KEY must decode to exactly 32 bytes")

        if self.ai_short_answer_enabled and (
            not self.openrouter_grading_route
            or not self.openrouter_api_key
            or not self.openrouter_api_key.get_secret_value().strip()
            or not (self.consent_model_processing_version or "").strip()
            or not self.database_url
        ):
            raise ValueError("Short answers require an approved route, key, consent version and DB")

        if self.extraction_provider == "openrouter" and self.ai_extraction_enabled:
            if (
                not self.openrouter_api_key
                or not self.openrouter_api_key.get_secret_value().strip()
            ):
                raise ValueError("MEMORA_OPENROUTER_API_KEY is required for extraction")
            if not self.openrouter_model:
                raise ValueError("MEMORA_OPENROUTER_MODEL is required for extraction")
            route = self.openrouter_extraction_route
            if route is None or route.model != self.openrouter_model:
                raise ValueError("MEMORA_OPENROUTER_EXTRACTION_ROUTE must approve this model")

        if self.environment in {"staging", "production"} and self.notification_provider == "fcm":
            if not self.fcm_project_id or not self.fcm_project_id.strip():
                raise ValueError(
                    "MEMORA_FCM_PROJECT_ID is required when MEMORA_NOTIFICATION_PROVIDER is fcm"
                )
            has_sa = bool(
                (
                    self.fcm_service_account_json
                    and self.fcm_service_account_json.get_secret_value().strip()
                )
                or (self.fcm_service_account_file and self.fcm_service_account_file.strip())
            )
            if not has_sa:
                raise ValueError(
                    "FCM service-account credentials are required when "
                    "MEMORA_NOTIFICATION_PROVIDER is fcm"
                )

        for origin in self.cors_allowed_origins:
            stripped = origin.strip()
            if stripped == "*" and self.environment in {"staging", "production"}:
                raise ValueError("Wildcard CORS origin '*' is prohibited in staging and production")
            if stripped != "*":
                parsed_origin = urlparse(stripped)
                if parsed_origin.scheme not in {"http", "https"} or not parsed_origin.netloc:
                    raise ValueError("MEMORA_CORS_ALLOWED_ORIGINS entries must be valid origins")
                if (
                    self.environment in {"staging", "production"}
                    and parsed_origin.scheme != "https"
                ):
                    raise ValueError("CORS origins must use HTTPS in staging and production")
        return self

    @property
    def docs_enabled(self) -> bool:
        return self.environment in {"local", "development"}

    @property
    def oidc_issuer(self) -> str | None:
        return f"{self.supabase_url}/auth/v1" if self.supabase_url else None

    @property
    def oidc_jwks_url(self) -> str | None:
        return f"{self.oidc_issuer}/.well-known/jwks.json" if self.oidc_issuer else None

    @property
    def consent_policy_versions(self) -> dict[str, str]:
        values = {
            "terms": self.consent_terms_version,
            "privacy": self.consent_privacy_version,
            "material_processing": self.consent_material_processing_version,
            "model_processing": self.consent_model_processing_version,
            "notifications": self.consent_notifications_version,
        }
        return {name: version for name, version in values.items() if version is not None}


@lru_cache
def get_settings() -> Settings:
    return Settings()
