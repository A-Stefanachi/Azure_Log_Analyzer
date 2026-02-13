"""YAML configuration loading with Pydantic validation."""

from pathlib import Path

import yaml
from pydantic import ValidationError

from log_analyzer.classes import AppSettings, SourceConfig


def load_settings(path: Path) -> AppSettings:
    """Load and validate global application settings from YAML.

    Args:
        path: Path to the settings.yaml file.

    Returns:
        Validated AppSettings instance.

    Raises:
        FileNotFoundError: If the YAML file does not exist.
        ValueError: If validation fails.
    """
    if not path.exists():
        raise FileNotFoundError(f"Settings file not found: {path}")

    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if raw is None:
        raw = {}

    try:
        return AppSettings(**raw)
    except ValidationError as exc:
        raise ValueError(f"Invalid settings in {path}: {exc}") from exc


def load_source_config(path: Path) -> SourceConfig:
    """Load and validate a source-specific configuration from YAML.

    Args:
        path: Path to the source config YAML file (e.g. adf_config.yaml).

    Returns:
        Validated SourceConfig instance.

    Raises:
        FileNotFoundError: If the YAML file does not exist.
        ValueError: If validation fails.
    """
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if raw is None:
        raw = {}

    try:
        return SourceConfig(**raw)
    except (ValidationError, TypeError) as exc:
        raise ValueError(f"Invalid source config in {path}: {exc}") from exc
