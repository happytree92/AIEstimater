"""Application settings, read only from environment variables.

Every variable is documented in `.env.example` (DEVELOPER_PLAN §2.2). The app never
reads a `.env` file itself; Docker Compose or the shell provides the environment.
Missing or invalid required values fail at startup, not at first use.
"""

import re
from enum import StrEnum
from pathlib import Path

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    """Where the app runs. Anything other than `dev` hides developer-only surfaces."""

    DEV = "dev"
    TEST = "test"
    PROD = "prod"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class _EnvSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ESTIMATOR_",
        env_file=None,
        extra="ignore",
        frozen=True,
        # Never echo rejected values (they may be secrets) in validation errors.
        hide_input_in_errors=True,
    )


_ROLE_NAME = re.compile(r"[a-z_][a-z0-9_]{0,62}")
# Names PostgreSQL treats specially in GRANT and REVOKE even when quoted ("public" is the
# PUBLIC pseudo-role), and the pg_ prefix it reserves for its own roles.
_RESERVED_ROLE_NAMES = frozenset({"public", "none", "current_user", "current_role", "session_user"})


def is_safe_role_name(role: str) -> bool:
    """True if `role` can name the runtime database role (plan §8.1, D-052)."""
    return (
        _ROLE_NAME.fullmatch(role) is not None
        and role not in _RESERVED_ROLE_NAMES
        and not role.startswith("pg_")
    )


class DatabaseSettings(_EnvSettings):
    """What the `migrate` mode needs: only the database connection."""

    # SQLAlchemy URL using the psycopg 3 driver, for example
    # postgresql+psycopg://estimator:<password>@postgres:5432/estimator
    database_url: SecretStr

    # The role that estimator-api (and, from M4, the worker) log in as (plan §8.1). When set,
    # `migrate upgrade` grants it data access only: SELECT, INSERT, UPDATE and DELETE on
    # every table and SELECT on alembic_version, and nothing that changes the schema. Unset in
    # development, where one role does everything.
    db_runtime_role: str | None = None

    @field_validator("db_runtime_role")
    @classmethod
    def _runtime_role_name(cls, value: str | None) -> str | None:
        if value is not None and not is_safe_role_name(value):
            raise ValueError(
                "must be lower-case letters, digits and underscores (at most 63), and not "
                "public, none, a CURRENT_/SESSION_ keyword or a pg_ name"
            )
        return value

    @field_validator("database_url")
    @classmethod
    def _psycopg_url(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("must start with postgresql+psycopg://")
        return value


class Settings(DatabaseSettings):
    """Configuration for the API. Variables use the `ESTIMATOR_` prefix."""

    # Default to production so a missing variable never exposes developer surfaces.
    env: Environment = Environment.PROD
    log_level: LogLevel = LogLevel.INFO

    # Internal bearer key shared only with Open WebUI. At least 32 characters;
    # generate one with `openssl rand -hex 32`.
    api_key: SecretStr = Field(min_length=32)

    # Anthropic API key. Keeps the provider's standard variable name, without the
    # ESTIMATOR_ prefix (ADR-0019). Only estimator-api holds it; Open WebUI never does.
    local_only: bool = False
    anthropic_api_key: SecretStr | None = Field(
        default=None, min_length=1, validation_alias="ANTHROPIC_API_KEY"
    )

    # Directory holding `profiles/` and `prompts/`. In production the private deploy
    # repo's `config/` is mounted here read-only.
    config_dir: Path = Path()

    # Runs the chat when there is no Anthropic key (ADR-0040), and looks things up on the web.
    openai_key: SecretStr | None = Field(default=None, min_length=1)
    openai_model: str = Field(default="gpt-4.1", pattern=r"^[A-Za-z0-9._-]{1,100}$")
    # Messages to the AI company are deleted after this many days (ADR-0051).
    keep_ai_messages_days: int = Field(default=90, ge=1, le=3650)
    # Whether the app opens a supplier's cart link that the owner pastes (ADR-0049). Off: it asks
    # for the page's text.
    open_cart_links: bool = True
    # Ask the free service of the US road safety agency about a VIN in the chat (ADR-0054).
    look_up_vins: bool = True
    # Where the owner's browser finds the workspace. Links to a PDF in the chat start with it.
    workspace_url: str = Field(
        default="http://localhost:8010",
        max_length=200,
        pattern=r"^https?://[A-Za-z0-9.-]+(:\d{1,5})?$",
    )
    # Workspace routes are opt-in and independent of the internal API credential.
    workspace_password: SecretStr | None = Field(default=None, min_length=16)
    admin_password: SecretStr | None = Field(default=None, min_length=16)

    @model_validator(mode="after")
    def distinct_access(self) -> Settings:
        if (
            not self.local_only
            and self.anthropic_api_key is None
            and not (self.openai_key and self.workspace_password)
        ):
            raise ValueError(
                "ANTHROPIC_API_KEY, or ESTIMATOR_OPENAI_KEY with workspace access, is required "
                "unless local-only mode is enabled"
            )
        if self.local_only and self.workspace_password is None:
            raise ValueError("Local-only mode requires workspace access")
        credentials = [
            item.get_secret_value()
            for item in (
                self.api_key,
                self.anthropic_api_key,
                self.openai_key,
                self.workspace_password,
                self.admin_password,
            )
            if item is not None
        ]
        if self.workspace_password is not None and len(credentials) != len(set(credentials)):
            raise ValueError("Use independent workspace, administrator and service credentials")
        return self
