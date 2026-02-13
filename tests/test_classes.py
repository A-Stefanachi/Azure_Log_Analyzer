"""Tests for shared Pydantic models, enums, and Protocol definitions."""

import pytest
from pydantic import ValidationError

from log_analyzer.classes import (
    AdfRates,
    AnalysisSummary,
    AppSettings,
    ColumnMapping,
    CostConfig,
    DbrRates,
    PipelineCost,
    PipelineKPI,
    RunStatus,
    SLAConfig,
    SourceConfig,
)

# ---------- RunStatus enum ----------


class TestRunStatus:
    def test_succeeded_value(self) -> None:
        assert RunStatus.SUCCEEDED == "Succeeded"

    def test_failed_value(self) -> None:
        assert RunStatus.FAILED == "Failed"

    def test_in_progress_value(self) -> None:
        assert RunStatus.IN_PROGRESS == "InProgress"

    def test_is_string(self) -> None:
        assert isinstance(RunStatus.SUCCEEDED, str)


# ---------- SLAConfig ----------


class TestSLAConfig:
    def test_defaults(self) -> None:
        sla = SLAConfig(default_minutes=60)
        assert sla.default_minutes == 60
        assert sla.overrides == {}

    def test_with_overrides(self) -> None:
        sla = SLAConfig(default_minutes=60, overrides={"PL_X": 120.0})
        assert sla.overrides["PL_X"] == 120.0

    def test_negative_minutes_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SLAConfig(default_minutes=-1)


# ---------- ColumnMapping ----------


class TestColumnMapping:
    def test_minimal_valid(self) -> None:
        mapping = ColumnMapping(
            timestamp="TimeGenerated [UTC]",
            timestamp_format="%m/%d/%Y, %I:%M:%S.%f %p",
        )
        assert mapping.timestamp == "TimeGenerated [UTC]"
        assert mapping.run_id is None

    def test_full_adf_mapping(self) -> None:
        mapping = ColumnMapping(
            timestamp="TimeGenerated [UTC]",
            timestamp_format="%m/%d/%Y, %I:%M:%S.%f %p",
            run_id="RunId",
            pipeline_name="PipelineName",
            status="Status",
            start_time="Start [UTC]",
            end_time="End [UTC]",
            resource_id="ResourceId",
            tags="Tags",
        )
        assert mapping.resource_id == "ResourceId"


# ---------- SourceConfig ----------


class TestSourceConfig:
    def test_adf_config(self) -> None:
        config = SourceConfig(
            source={"type": "adf", "file_pattern": "input/ADF_*.csv", "delimiter": ","},
            columns=ColumnMapping(
                timestamp="TimeGenerated [UTC]",
                timestamp_format="%m/%d/%Y, %I:%M:%S.%f %p",
            ),
            status_mapping={"success": ["Succeeded"], "failed": ["Failed"]},
            environment_keywords=["DEV", "PRD"],
            metrics=["failure_rate"],
        )
        assert config.source["type"] == "adf"
        assert "failure_rate" in config.metrics

    def test_missing_source_rejected(self) -> None:
        with pytest.raises(ValidationError):
            SourceConfig(
                source=None,  # type: ignore[arg-type]
                columns=ColumnMapping(
                    timestamp="ts",
                    timestamp_format="%Y",
                ),
                status_mapping={},
                environment_keywords=[],
                metrics=[],
            )


# ---------- AppSettings ----------


class TestAppSettings:
    def test_defaults(self) -> None:
        settings = AppSettings()
        assert settings.log_level == "INFO"
        assert settings.output_dir == "reports/"
        assert settings.duckdb_log_path == "logs/app_logs.duckdb"

    def test_custom_values(self) -> None:
        settings = AppSettings(
            log_level="DEBUG",
            output_dir="out/",
            duckdb_log_path="db/logs.duckdb",
        )
        assert settings.log_level == "DEBUG"


# ---------- PipelineKPI ----------


class TestPipelineKPI:
    def test_minimal_kpi(self) -> None:
        kpi = PipelineKPI(
            name="test_pipeline",
            sum_failed=2,
            sum_success=8,
            failed_rate=0.2,
            avg_duration_min=5.0,
            p50_duration_min=4.5,
            p90_duration_min=7.0,
            p99_duration_min=9.0,
            executions_per_day=1.0,
            max_failure_streak=1,
        )
        assert kpi.name == "test_pipeline"
        assert kpi.owner is None
        assert kpi.stddev_duration_min is None

    def test_full_kpi(self) -> None:
        kpi = PipelineKPI(
            name="pl",
            owner="TeamX",
            trigger_source="ADF",
            sum_failed=1,
            sum_success=9,
            failed_rate=0.1,
            avg_duration_min=10.0,
            stddev_duration_min=2.0,
            p50_duration_min=9.0,
            p90_duration_min=12.0,
            p99_duration_min=15.0,
            executions_per_day=2.0,
            max_failure_streak=1,
            mttr_minutes=30.0,
            peak_hour_utc=14,
            sla_breach_count=0,
            sla_compliance_pct=100.0,
        )
        assert kpi.sla_compliance_pct == 100.0


# ---------- AnalysisSummary ----------


class TestAnalysisSummary:
    def test_valid_summary(self) -> None:
        summary = AnalysisSummary(
            source_type="adf",
            environment="PRD",
            resource_name="contoso-adf-analytics-001-prd",
            resource_group="RG-CONTOSO-ANALYTICS-PRD",
            date_start="2026-02-01",
            date_end="2026-02-10",
            total_days=10,
            total_pipelines=5,
            total_executions=100,
        )
        assert summary.total_days == 10

    def test_missing_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            AnalysisSummary(
                source_type="adf",
                environment="PRD",
                # missing required fields
            )  # type: ignore[call-arg]


# ---------- CostConfig ----------


class TestCostConfig:
    def test_defaults(self) -> None:
        cfg = CostConfig()
        assert cfg.enabled is False
        assert cfg.currency == "USD"
        assert cfg.region == "westeurope"
        assert cfg.exchange_rate is None
        assert cfg.adf_default_diu == 4
        assert cfg.adf_data_movement_fraction == 0.0
        assert cfg.adf_use_managed_vnet is False
        assert cfg.adf_external_activity_fraction == 0.0
        assert cfg.adf_inactive_pipeline_count == 0
        assert cfg.dbr_tier == "standard"
        assert cfg.dbr_avg_dbu_per_hour == 4.0
        assert cfg.dbr_vm_cost_per_dbu_hour == 0.35
        assert cfg.dbr_dbu_overrides == {}
        assert cfg.dbr_interactive_daily_uptime_hours == 0.0

    def test_custom_values(self) -> None:
        cfg = CostConfig(
            enabled=True,
            currency="EUR",
            region="northeurope",
            adf_use_managed_vnet=True,
            adf_external_activity_fraction=0.3,
            adf_inactive_pipeline_count=20,
            dbr_tier="premium",
            dbr_avg_dbu_per_hour=4.5,
            dbr_dbu_overrides={"ETL_Main": 6.0},
            dbr_interactive_daily_uptime_hours=4.0,
        )
        assert cfg.enabled is True
        assert cfg.adf_use_managed_vnet is True
        assert cfg.adf_external_activity_fraction == 0.3
        assert cfg.adf_inactive_pipeline_count == 20
        assert cfg.dbr_dbu_overrides["ETL_Main"] == 6.0
        assert cfg.dbr_interactive_daily_uptime_hours == 4.0

    def test_source_config_accepts_cost(self) -> None:
        config = SourceConfig(
            source={"type": "adf", "file_pattern": "*.csv", "delimiter": ","},
            columns=ColumnMapping(timestamp="ts", timestamp_format="%Y"),
            cost=CostConfig(enabled=True, region="eastus"),
        )
        assert config.cost is not None
        assert config.cost.region == "eastus"

    def test_source_config_cost_defaults_none(self) -> None:
        config = SourceConfig(
            source={"type": "adf", "file_pattern": "*.csv", "delimiter": ","},
            columns=ColumnMapping(timestamp="ts", timestamp_format="%Y"),
        )
        assert config.cost is None


# ---------- AdfRates ----------


class TestAdfRates:
    def test_valid_rates(self) -> None:
        rates = AdfRates(
            orchestration_rate=1.0,
            pipeline_activity_rate=0.001,
            diu_rate=0.25,
        )
        assert rates.orchestration_rate == 1.0
        assert rates.diu_rate == 0.25
        assert rates.external_activity_rate == 0.0

    def test_external_activity_rate(self) -> None:
        rates = AdfRates(
            orchestration_rate=1.0,
            pipeline_activity_rate=0.005,
            diu_rate=0.25,
            external_activity_rate=1.0,
        )
        assert rates.external_activity_rate == 1.0

    def test_missing_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            AdfRates(orchestration_rate=1.0)  # type: ignore[call-arg]


# ---------- DbrRates ----------


class TestDbrRates:
    def test_valid_rates(self) -> None:
        rates = DbrRates(
            job_compute_dbu_rate=0.15,
            all_purpose_dbu_rate=0.40,
        )
        assert rates.job_compute_dbu_rate == 0.15

    def test_missing_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            DbrRates(job_compute_dbu_rate=0.15)  # type: ignore[call-arg]


# ---------- PipelineCost ----------


class TestPipelineCost:
    def test_minimal_cost(self) -> None:
        cost = PipelineCost(
            name="PL_A",
            estimated_cost=100.0,
            wasted_cost=10.0,
            cost_per_execution=1.0,
            compute_cost=80.0,
        )
        assert cost.orchestration_cost == 0.0
        assert cost.vm_cost == 0.0
        assert cost.interactive_cost_share is None

    def test_full_cost(self) -> None:
        cost = PipelineCost(
            name="PL_B",
            estimated_cost=200.0,
            wasted_cost=50.0,
            cost_per_execution=2.0,
            compute_cost=150.0,
            orchestration_cost=50.0,
            vm_cost=30.0,
            interactive_cost_share=0.75,
        )
        assert cost.orchestration_cost == 50.0
        assert cost.vm_cost == 30.0
        assert cost.interactive_cost_share == 0.75
