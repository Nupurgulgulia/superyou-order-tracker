"""Loads YAML config. All paths are relative to the backend/ folder."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

BACKEND_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BACKEND_DIR / "config"

WEEK_BASES = ("po_date", "appointment_date", "grn_date")


def _load(name: str) -> dict[str, Any]:
    with open(CONFIG_DIR / name, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def mapping() -> dict[str, Any]:
    return _load("mapping.yaml")


def settings() -> dict[str, Any]:
    s = _load("settings.yaml")
    if s.get("week_basis") not in WEEK_BASES:
        raise ValueError(f"settings.yaml week_basis must be one of {WEEK_BASES}")
    return s


def rules() -> dict[str, Any]:
    return _load("rules.yaml")


def taxonomy() -> dict[str, Any]:
    return _load("taxonomy.yaml")


def read_only_demo() -> bool:
    """SUPERYOU_READ_ONLY_DEMO=1 (environment) overrides settings.yaml."""
    env = os.environ.get("SUPERYOU_READ_ONLY_DEMO")
    if env is not None:
        return env.strip().lower() in ("1", "true", "yes")
    return bool(settings().get("read_only_demo", False))


def tagging() -> dict[str, Any]:
    t = {"confidence_threshold": 0.7, "llm_enabled": False, "llm_provider": "anthropic",
         "llm_model": "claude-opus-5-5", "llm_api_key_env": "ANTHROPIC_API_KEY", "prompt_version": "v1"}
    t.update(settings().get("tagging") or {})
    return t


def database_path() -> Path:
    """SUPERYOU_DB (environment variable) overrides settings.yaml; used by tests."""
    override = os.environ.get("SUPERYOU_DB")
    return Path(override).resolve() if override else (BACKEND_DIR / settings()["database"]).resolve()
