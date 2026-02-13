"""Shared Pydantic models, Protocol definitions, and enums."""

from enum import StrEnum
from typing import Protocol, runtime_checkable

import pandas as pd
from pydantic import BaseModel, Field

# ---------- Enums ----------


class RunStatus(StrEnum):
    """Terminal and in-progress statuses for pipeline runs."""

    SUCCEEDED = "Succeeded"
    FAILED = "Failed"
    IN_PROGRESS = "InProgress"


# ---------- Config Models ----------


class SLAConfig(BaseModel):
    """SLA thresholds for pipeline duration."""

    default_minutes: float = Field(ge=0)
    overrides: dict[str, float] = Field(default_factory=dict)


class ColumnMapping(BaseModel):
    """Maps logical column names to physical CSV header names."""

    timestamp: str
    timestamp_format: str
    run_id: str | None = None
    pipeline_name: str | None = None
    status: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    resource_id: str | None = None
    tags: str | None = None
    failure_type: str | None = None
    parameters: str | None = None
    predecessors: str | None = None
    request_params: str | None = None
    action_name: str | None = None
    user_agent: str | None = None


class IdentityRulesConfig(BaseModel):
    """Rules for filtering identities in Databricks audit logs.

    Uses regex patterns to distinguish human user emails from
    service principal identities. Rows matching user patterns
    (and not matching service principal patterns) are excluded.
    """

    column: str = "Identity"
    email_field: str = "email"
    exclude_user_emails: bool = True
    user_patterns: list[str] = Field(
        default_factory=lambda: [r"^[a-zA-Z].*\.[a-zA-Z].*@"]
    )
    service_principal_patterns: list[str] = Field(
        default_factory=lambda: [r"^[0-9a-f]{8}-"]
    )


class CostConfig(BaseModel):
    """Configuration for cost estimation using Azure Retail Prices API.

    When ``exchange_rate`` is None (the default), the rate is
    auto-fetched from the ECB at runtime.  Set an explicit float
    value to use a manual override and skip the ECB lookup.
    """

    enabled: bool = False
    currency: str = "USD"
    region: str = "westeurope"
    exchange_rate: float | None = None
    adf_default_diu: int = 4
    adf_activities_per_pipeline: int = 3
    adf_data_movement_fraction: float = 0.0
    adf_use_managed_vnet: bool = False
    adf_external_activity_fraction: float = 0.0
    adf_inactive_pipeline_count: int = 0
    dbr_tier: str = "standard"
    dbr_avg_dbu_per_hour: float = 4.0
    dbr_vm_cost_per_dbu_hour: float = 0.35
    dbr_dbu_overrides: dict[str, float] = Field(default_factory=dict)
    dbr_interactive_daily_uptime_hours: float = 0.0


class SourceConfig(BaseModel):
    """Full configuration for a single log source (ADF or DBR)."""

    source: dict[str, str]
    columns: ColumnMapping
    status_mapping: dict[str, list[str]] = Field(default_factory=dict)
    environment_keywords: list[str] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    sla: SLAConfig | None = None
    action_mapping: dict[str, str] | None = None
    trigger_rules: dict[str, str | list[str] | bool] | None = None
    identity_rules: IdentityRulesConfig | None = None
    cost: CostConfig | None = None


class BusinessHoursConfig(BaseModel):
    """Business hours definition for off-hours activity detection."""

    start: int = 7
    end: int = 19
    weekdays_only: bool = True


class AppSettings(BaseModel):
    """Global application settings loaded from settings.yaml."""

    log_level: str = "INFO"
    duckdb_log_path: str = "logs/app_logs.duckdb"
    output_dir: str = "reports/"
    filename_template: str = "{source_type}_KPI_Report_{environment}_{timestamp}.xlsx"
    business_hours: BusinessHoursConfig = Field(default_factory=BusinessHoursConfig)


# ---------- Data Models ----------


class PipelineKPI(BaseModel):
    """KPI metrics for a single pipeline or trigger identifier."""

    name: str
    owner: str | None = None
    trigger_source: str | None = None
    sum_failed: int
    sum_success: int
    failed_rate: float
    avg_duration_min: float
    stddev_duration_min: float | None = None
    p50_duration_min: float
    p90_duration_min: float
    p99_duration_min: float
    executions_per_day: float
    max_failure_streak: int
    mttr_minutes: float | None = None
    peak_hour_utc: int | None = None
    sla_breach_count: int = 0
    sla_compliance_pct: float | None = None
    cluster_type: str | None = None
    interactive_cluster_pct: float | None = None


class PipelineRisk(BaseModel):
    """ISO 31000 risk assessment for a single pipeline."""

    name: str
    likelihood: int
    impact: int
    risk_score: int
    risk_level: str


class AnalysisSummary(BaseModel):
    """Report-level metadata for the analysis run."""

    source_type: str
    environment: str
    resource_name: str
    resource_group: str
    date_start: str
    date_end: str
    total_days: int
    total_pipelines: int
    total_executions: int


# ---------- Cost Models ----------


class AdfRates(BaseModel):
    """Resolved ADF unit prices from the Azure Retail Prices API."""

    orchestration_rate: float
    pipeline_activity_rate: float
    diu_rate: float
    external_activity_rate: float = 0.0


class DbrRates(BaseModel):
    """Resolved Databricks DBU unit prices from the Azure Retail Prices API."""

    job_compute_dbu_rate: float
    all_purpose_dbu_rate: float


class ExchangeRateResult(BaseModel):
    """Result of an ECB exchange rate lookup."""

    source_currency: str
    target_currency: str
    rate: float
    ecb_date: str
    fetched_at: str


class PipelineCost(BaseModel):
    """Estimated cost breakdown for a single pipeline."""

    name: str
    estimated_cost: float
    wasted_cost: float
    cost_per_execution: float
    compute_cost: float
    orchestration_cost: float = 0.0
    vm_cost: float = 0.0
    interactive_cost_share: float | None = None


# ---------- Protocol ----------


@runtime_checkable
class Analyzer(Protocol):
    """Interface that all source analyzers must implement."""

    def load(self, path: str) -> pd.DataFrame:
        """Load CSV data from the given path/pattern."""
        ...

    def parse(self, df: pd.DataFrame) -> pd.DataFrame:
        """Parse and enrich the raw DataFrame."""
        ...

    def compute_metrics(self, df: pd.DataFrame) -> list[PipelineKPI]:
        """Compute KPIs grouped by pipeline/trigger."""
        ...

    def get_summary(self) -> AnalysisSummary:
        """Return report-level metadata."""
        ...
