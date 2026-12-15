from __future__ import annotations

import os
from math import isfinite
from numbers import Real
from unicodedata import category

DEFAULT_REVIEW_MODEL_ID = "claude-opus-5-5"
# Set per deployment; the internal gateway address is not kept in the repository.
DEFAULT_MAI_BASE_URL = ""
DEFAULT_MAI_MODEL_ID = "us.anthropic.claude-sonnet-4-6"
DEFAULT_MAI_GEMINI_MODEL_ID = "gemini-3.8-flash"
# The Render starter instance has 512 MB of memory; raise this only with the plan.
MAX_UPLOAD_BYTES = 80 * 1024 * 1024
_SUPPORTED_MODEL_PROVIDERS = frozenset({"anthropic", "mai_posit"})
_SUPPORTED_RESEARCH_PROVIDERS = frozenset({"anthropic", "mai_google", "institutional"})


def _validate_ascii_config(value: object, *, name: str, allow_empty: bool = False) -> str:
    if value is None:
        trimmed = ""
    elif not isinstance(value, str):
        raise ValueError(f"{name} must be a string.")
    else:
        trimmed = value.strip()
    if not trimmed:
        if allow_empty:
            return ""
        raise ValueError(f"{name} must be a nonblank string.")
    if not trimmed.isascii() or any(ord(ch) < 32 or ord(ch) == 127 for ch in trimmed):
        raise ValueError(f"{name} contains invalid characters.")
    return trimmed


def _environment_bool(name: str, *, use_environment: bool = True) -> bool:
    if not use_environment:
        return False
    value = os.getenv(name)
    if value is None:
        return False
    normalized = value.strip().casefold()
    if normalized in {"false", "0", "no", "off"}:
        return False
    if normalized in {"true", "1", "yes", "on"}:
        return True
    raise ValueError(f"{name} environment value is invalid.")


def build_config(
    overrides: dict | None = None,
    *,
    use_environment: bool = True,
) -> dict:
    overrides = overrides or {}

    def environment(name: str, default: str) -> str:
        return os.getenv(name, default) if use_environment else default

    config = {
        "APP_RELEASE": environment("RENDER_GIT_COMMIT", "")
        or environment("APP_RELEASE", "dev"),
        "APP_ENV": environment("APP_ENV", "production"),
        "SMOKE_MODE": _environment_bool(
            "SMOKE_MODE",
            use_environment=use_environment,
        ),
        "ALLOW_VOLATILE_PROTOTYPE": _environment_bool(
            "ALLOW_VOLATILE_PROTOTYPE",
            use_environment=use_environment,
        ),
        "ANTHROPIC_API_KEY": environment("ANTHROPIC_API_KEY", ""),
        "ANTHROPIC_MODEL_ID": environment("ANTHROPIC_MODEL_ID", "claude-sonnet-4-5"),
        # Document-reading calls (review, repair, diagnostic map, readout, digests) need
        # a 1M-token context; research and the follow-on assistant keep the model above.
        "ANTHROPIC_REVIEW_MODEL_ID": environment(
            "ANTHROPIC_REVIEW_MODEL_ID", DEFAULT_REVIEW_MODEL_ID
        ),
        "MODEL_PROVIDER": environment("MODEL_PROVIDER", "anthropic"),
        "RESEARCH_PROVIDER": environment("RESEARCH_PROVIDER", ""),
        "MAI_BASE_URL": environment("MAI_BASE_URL", DEFAULT_MAI_BASE_URL),
        "MAI_OAUTH_INTEGRATION_GUID": environment("MAI_OAUTH_INTEGRATION_GUID", ""),
        "MAI_REVIEW_MODEL_ID": environment("MAI_REVIEW_MODEL_ID", DEFAULT_MAI_MODEL_ID),
        "MAI_MODEL_ID": environment("MAI_MODEL_ID", DEFAULT_MAI_MODEL_ID),
        "MAI_GEMINI_MODEL_ID": environment(
            "MAI_GEMINI_MODEL_ID", DEFAULT_MAI_GEMINI_MODEL_ID
        ),
        "MAI_TEAM_NAME": environment("MAI_TEAM_NAME", ""),
        "MAI_SOURCE_TYPE": environment("MAI_SOURCE_TYPE", "job"),
        "POSIT_ENABLE_PROBE": _environment_bool(
            "POSIT_ENABLE_PROBE",
            use_environment=use_environment,
        ),
        "ENABLE_PEER_EMAIL_DRAFT": _environment_bool(
            "ENABLE_PEER_EMAIL_DRAFT",
            use_environment=use_environment,
        ),
        "REGISTRY_BUNDLE_PATH": environment("REGISTRY_BUNDLE_PATH", ""),
        "REGISTRY_BUNDLE_SHA256": environment("REGISTRY_BUNDLE_SHA256", ""),
        "ALLOW_SYNTHETIC_REGISTRY": False,
        "MAX_CONTENT_LENGTH": MAX_UPLOAD_BYTES,
        "RESEARCH_MAX_ATTEMPTS": int(environment("RESEARCH_MAX_ATTEMPTS", "1")),
        "RESEARCH_ATTEMPT_TIMEOUT_SECONDS": float(
            environment("RESEARCH_ATTEMPT_TIMEOUT_SECONDS", "180")
        ),
        "RESEARCH_TOTAL_BUDGET_SECONDS": float(
            environment("RESEARCH_TOTAL_BUDGET_SECONDS", "300")
        ),
        "RESEARCH_MINIMUM_CLAIMS": int(environment("RESEARCH_MINIMUM_CLAIMS", "4")),
        "RESEARCH_MINIMUM_PUBLISHERS": int(
            environment("RESEARCH_MINIMUM_PUBLISHERS", "2")
        ),
        "RESEARCH_RETRY_BACKOFF_SECONDS": float(
            environment("RESEARCH_RETRY_BACKOFF_SECONDS", "1")
        ),
        "RESEARCH_RECOVERY_TIMEOUT_SECONDS": float(
            environment("RESEARCH_RECOVERY_TIMEOUT_SECONDS", "8.0")
        ),
        "RESEARCH_RECOVERY_MAX_BYTES": int(
            environment("RESEARCH_RECOVERY_MAX_BYTES", "500000")
        ),
        "RELIEFWEB_APP_NAME": environment("RELIEFWEB_APP_NAME", ""),
        "SESSION_TTL_SECONDS": (
            overrides["SESSION_TTL_SECONDS"]
            if "SESSION_TTL_SECONDS" in overrides
            else int(environment("SESSION_TTL_SECONDS", "86400"))
        ),
        "PERSISTENCE_PATH": environment("PERSISTENCE_PATH", ""),
        "WORKER_POLL_SECONDS": float(environment("WORKER_POLL_SECONDS", "1")),
        "EVENT_STREAM_MAX_SECONDS": float(
            environment("EVENT_STREAM_MAX_SECONDS", "90")
        ),
        "START_BACKGROUND_RUNS": True,
        "TESTING": False,
    }
    config.update(overrides or {})
    if not isinstance(config["APP_ENV"], str) or not config["APP_ENV"].strip():
        raise ValueError("APP_ENV must be a nonblank string.")
    config["APP_ENV"] = config["APP_ENV"].strip().casefold()
    for name in (
        "SMOKE_MODE",
        "ALLOW_VOLATILE_PROTOTYPE",
        "POSIT_ENABLE_PROBE",
        "ENABLE_PEER_EMAIL_DRAFT",
    ):
        if type(config[name]) is not bool:
            raise ValueError(f"{name} must be a boolean.")
    if config["SMOKE_MODE"] and config["APP_ENV"] != "development":
        raise RuntimeError("SMOKE_MODE is development only.")
    for name in (
        "RESEARCH_MAX_ATTEMPTS",
        "RESEARCH_MINIMUM_CLAIMS",
        "RESEARCH_MINIMUM_PUBLISHERS",
        "SESSION_TTL_SECONDS",
    ):
        if type(config[name]) is not int or config[name] <= 0:
            raise ValueError(f"{name} must be a positive integer.")
    for name, positive in (
        ("RESEARCH_ATTEMPT_TIMEOUT_SECONDS", True),
        ("RESEARCH_TOTAL_BUDGET_SECONDS", True),
        ("RESEARCH_RETRY_BACKOFF_SECONDS", False),
        ("RESEARCH_RECOVERY_TIMEOUT_SECONDS", True),
        ("WORKER_POLL_SECONDS", True),
        ("EVENT_STREAM_MAX_SECONDS", True),
    ):
        value = config[name]
        if isinstance(value, bool) or not isinstance(value, Real) or not isfinite(value):
            raise ValueError(f"{name} must be a finite number.")
        if value < 0 or (positive and value <= 0):
            raise ValueError(f"{name} has an invalid bound.")
    if config["RESEARCH_ATTEMPT_TIMEOUT_SECONDS"] > config["RESEARCH_TOTAL_BUDGET_SECONDS"]:
        raise ValueError("Research attempt timeout cannot exceed total budget.")
    if type(config["RESEARCH_RECOVERY_MAX_BYTES"]) is not int or not (
        10_000 <= config["RESEARCH_RECOVERY_MAX_BYTES"] <= 2_000_000
    ):
        raise ValueError("RESEARCH_RECOVERY_MAX_BYTES must be an integer from 10000 to 2000000.")
    if config["RELIEFWEB_APP_NAME"] is None:
        config["RELIEFWEB_APP_NAME"] = ""
    elif not isinstance(config["RELIEFWEB_APP_NAME"], str):
        raise ValueError("RELIEFWEB_APP_NAME must be a string.")
    elif any(
        category(character) == "Cc" for character in config["RELIEFWEB_APP_NAME"]
    ):
        raise ValueError("RELIEFWEB_APP_NAME cannot contain control characters.")
    config["RELIEFWEB_APP_NAME"] = config["RELIEFWEB_APP_NAME"].strip()
    config["ANTHROPIC_API_KEY"] = config["ANTHROPIC_API_KEY"].strip()
    if not isinstance(config["MODEL_PROVIDER"], str) or not config["MODEL_PROVIDER"].strip():
        raise ValueError("MODEL_PROVIDER must be a nonblank string.")
    config["MODEL_PROVIDER"] = config["MODEL_PROVIDER"].strip().casefold()
    if config["MODEL_PROVIDER"] not in _SUPPORTED_MODEL_PROVIDERS:
        raise ValueError("MODEL_PROVIDER is unsupported.")
    if config["RESEARCH_PROVIDER"] is None:
        config["RESEARCH_PROVIDER"] = ""
    elif not isinstance(config["RESEARCH_PROVIDER"], str):
        raise ValueError("RESEARCH_PROVIDER must be a string.")
    config["RESEARCH_PROVIDER"] = config["RESEARCH_PROVIDER"].strip().casefold()
    if not config["RESEARCH_PROVIDER"]:
        config["RESEARCH_PROVIDER"] = (
            "mai_google" if config["MODEL_PROVIDER"] == "mai_posit" else "anthropic"
        )
    if config["RESEARCH_PROVIDER"] not in _SUPPORTED_RESEARCH_PROVIDERS:
        raise ValueError("RESEARCH_PROVIDER is unsupported.")
    config["MAI_BASE_URL"] = _validate_ascii_config(
        config["MAI_BASE_URL"], name="MAI_BASE_URL", allow_empty=True
    ).rstrip("/")
    if config["MAI_BASE_URL"] and not config["MAI_BASE_URL"].startswith("https://"):
        raise ValueError("MAI_BASE_URL must be an https URL.")
    config["MAI_OAUTH_INTEGRATION_GUID"] = _validate_ascii_config(
        config["MAI_OAUTH_INTEGRATION_GUID"],
        name="MAI_OAUTH_INTEGRATION_GUID",
        allow_empty=True,
    )
    config["MAI_REVIEW_MODEL_ID"] = _validate_ascii_config(
        config["MAI_REVIEW_MODEL_ID"], name="MAI_REVIEW_MODEL_ID"
    )
    config["MAI_MODEL_ID"] = _validate_ascii_config(
        config["MAI_MODEL_ID"], name="MAI_MODEL_ID"
    )
    config["MAI_GEMINI_MODEL_ID"] = _validate_ascii_config(
        config["MAI_GEMINI_MODEL_ID"], name="MAI_GEMINI_MODEL_ID"
    )
    config["MAI_TEAM_NAME"] = _validate_ascii_config(
        config["MAI_TEAM_NAME"], name="MAI_TEAM_NAME", allow_empty=True
    )
    config["MAI_SOURCE_TYPE"] = _validate_ascii_config(
        config["MAI_SOURCE_TYPE"], name="MAI_SOURCE_TYPE"
    )
    if (
        not config["TESTING"]
        and not config["SMOKE_MODE"]
        and config["MODEL_PROVIDER"] == "anthropic"
        and not config["ANTHROPIC_API_KEY"]
    ):
        raise RuntimeError("ANTHROPIC_API_KEY is required outside tests.")
    return config
