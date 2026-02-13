"""Tests for YAML config loading and Pydantic validation."""

from pathlib import Path

import pytest

from log_analyzer.classes import AppSettings, SourceConfig
from log_analyzer.config_loader import load_settings, load_source_config


@pytest.fixture()
def settings_yaml(tmp_path: Path) -> Path:
    """Create a valid settings.yaml in a temp directory."""
    content = """
log_level: DEBUG
duckdb_log_path: logs/test.duckdb
output_dir: output/
filename_template: "{source_type}_{environment}_{timestamp}.xlsx"
business_hours:
  start: 8
  end: 18
  weekdays_only: false
"""
    p = tmp_path / "settings.yaml"
    p.write_text(content)
    return p


@pytest.fixture()
def adf_config_yaml(tmp_path: Path) -> Path:
    """Create a valid ADF config YAML."""
    content = """
source:
  type: adf
  file_pattern: "input/ADF_*.csv"
  delimiter: ","
columns:
  timestamp: "TimeGenerated [UTC]"
  timestamp_format: "%m/%d/%Y, %I:%M:%S.%f %p"
  run_id: "RunId"
  pipeline_name: "PipelineName"
  status: "Status"
  start_time: "Start [UTC]"
  end_time: "End [UTC]"
  resource_id: "ResourceId"
  tags: "Tags"
status_mapping:
  success:
    - "Succeeded"
  failed:
    - "Failed"
environment_keywords:
  - DEV
  - PRD
metrics:
  - failure_rate
  - avg_duration
sla:
  default_minutes: 60
  overrides:
    PL_X: 120
"""
    p = tmp_path / "adf_config.yaml"
    p.write_text(content)
    return p


class TestLoadSettings:
    def test_loads_valid_yaml(self, settings_yaml: Path) -> None:
        settings = load_settings(settings_yaml)
        assert isinstance(settings, AppSettings)
        assert settings.log_level == "DEBUG"
        assert settings.business_hours.start == 8
        assert settings.business_hours.weekdays_only is False

    def test_returns_defaults_for_minimal_yaml(self, tmp_path: Path) -> None:
        p = tmp_path / "minimal.yaml"
        p.write_text("{}")
        settings = load_settings(p)
        assert settings.log_level == "INFO"
        assert settings.output_dir == "reports/"

    def test_raises_on_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            load_settings(tmp_path / "nonexistent.yaml")


class TestLoadSourceConfig:
    def test_loads_adf_config(self, adf_config_yaml: Path) -> None:
        config = load_source_config(adf_config_yaml)
        assert isinstance(config, SourceConfig)
        assert config.source["type"] == "adf"
        assert config.columns.run_id == "RunId"
        assert config.sla is not None
        assert config.sla.overrides["PL_X"] == 120

    def test_raises_on_invalid_yaml(self, tmp_path: Path) -> None:
        p = tmp_path / "bad.yaml"
        p.write_text("source: null")
        with pytest.raises(ValueError):
            load_source_config(p)

    def test_raises_on_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            load_source_config(tmp_path / "gone.yaml")
