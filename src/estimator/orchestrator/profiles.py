"""Profiles: the pinned model, prompt, tools and limits behind each exposed model.

One YAML file per profile lives in `<config_dir>/profiles/<id>.yaml` and points at a
prompt file under the same config dir (DEVELOPER_PLAN §7.2, ADR-0020). Profiles are
loaded once at startup and validated strictly: an unknown key (for example the old
`temperature`) stops the app. Changing a profile means editing the file, bumping its
`version`, and restarting.
"""

import hashlib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

# Tool names the orchestrator can run. Empty until the M5 tool registry exists, so
# any profile that lists a tool is rejected rather than silently ignored.
KNOWN_TOOLS: frozenset[str] = frozenset()


class ProfileError(Exception):
    """A profile directory or file is invalid. The message names the file."""


class Effort(StrEnum):
    """How much the model thinks; replaces sampling parameters (ADR-0020)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"
    MAX = "max"


class RefusalFallback(StrEnum):
    """What happens when the model's safety classifiers decline a request."""

    NONE = "none"  # return the refusal to the user
    DEFAULT = "default"  # let the API retry on Anthropic's recommended model


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_tool_iterations: int = Field(ge=0, le=50)
    request_timeout_s: float = Field(gt=0, le=600)
    max_input_tokens: int = Field(gt=0)


class ProfileSpec(BaseModel):
    """A profile exactly as written in YAML."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")
    version: int = Field(ge=1)
    display_name: str = Field(min_length=1, max_length=100)
    enabled: bool = True
    # An exact model ID such as `claude-sonnet-5-5`; never an alias like `*-latest`.
    model: str = Field(pattern=r"^claude-[a-z0-9-]+[a-z0-9]$")
    max_tokens: int = Field(ge=1, le=128_000)
    effort: Effort
    refusal_fallback: RefusalFallback = RefusalFallback.NONE
    system_prompt: str = Field(min_length=1)
    tools: tuple[str, ...] = ()
    limits: Limits

    @field_validator("model")
    @classmethod
    def _no_alias(cls, value: str) -> str:
        if value.endswith("-latest"):
            raise ValueError("use an exact model ID, not a '-latest' alias")
        return value

    @field_validator("tools")
    @classmethod
    def _known_tools(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        unknown = sorted(set(value) - KNOWN_TOOLS)
        if unknown:
            raise ValueError(f"unknown tools: {', '.join(unknown)}")
        return value


@dataclass(frozen=True)
class Profile:
    """A validated profile with its prompt text and content hash."""

    spec: ProfileSpec
    system_prompt_text: str
    sha256: str

    @property
    def id(self) -> str:
        return self.spec.id


def profile_hash(profile_bytes: bytes, prompt_bytes: bytes) -> str:
    """SHA-256 over the profile file and its prompt file, length-prefixed."""
    digest = hashlib.sha256()
    for label, data in ((b"profile", profile_bytes), (b"prompt", prompt_bytes)):
        digest.update(label + b"\0" + len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


@dataclass(frozen=True)
class ProfileRegistry:
    """All loaded profiles, keyed by id. Only enabled profiles are served."""

    profiles: dict[str, Profile]

    def get(self, profile_id: str) -> Profile | None:
        profile = self.profiles.get(profile_id)
        return profile if profile is not None and profile.spec.enabled else None

    def enabled(self) -> list[Profile]:
        return [p for p in self.profiles.values() if p.spec.enabled]

    @classmethod
    def load(cls, config_dir: Path) -> Self:
        """Load and validate every `profiles/*.yaml` under `config_dir`."""
        root = config_dir.resolve()
        profile_dir = root / "profiles"
        if not profile_dir.is_dir():
            raise ProfileError(f"profile directory not found: {profile_dir}")
        files = sorted(profile_dir.glob("*.yaml"), key=lambda path: path.stem)
        if not files:
            raise ProfileError(f"no *.yaml profiles in {profile_dir}")
        profiles: dict[str, Profile] = {}
        for path in files:
            profile = _load_one(root, path)
            profiles[profile.id] = profile
        if not any(p.spec.enabled for p in profiles.values()):
            raise ProfileError("no enabled profiles")
        return cls(profiles=profiles)


def _load_one(root: Path, path: Path) -> Profile:
    name = path.name
    profile_bytes = path.read_bytes()
    try:
        raw = yaml.safe_load(profile_bytes)
    except yaml.YAMLError as exc:
        raise ProfileError(f"{name}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ProfileError(f"{name}: expected a mapping at the top level")
    try:
        spec = ProfileSpec.model_validate(raw)
    except ValidationError as exc:
        raise ProfileError(f"{name}: {exc}") from exc
    if path.stem != spec.id:
        raise ProfileError(f"{name}: file name must be '{spec.id}.yaml'")

    prompt_path = (root / spec.system_prompt).resolve()
    if not prompt_path.is_relative_to(root):
        raise ProfileError(f"{name}: system_prompt must be inside the config directory")
    if not prompt_path.is_file():
        raise ProfileError(f"{name}: system_prompt not found: {spec.system_prompt}")
    prompt_bytes = prompt_path.read_bytes()
    try:
        prompt_text = prompt_bytes.decode("utf-8").strip()
    except UnicodeDecodeError as exc:
        raise ProfileError(f"{name}: system_prompt is not UTF-8") from exc
    if not prompt_text:
        raise ProfileError(f"{name}: system_prompt is empty")

    return Profile(
        spec=spec,
        system_prompt_text=prompt_text,
        sha256=profile_hash(profile_bytes, prompt_bytes),
    )
