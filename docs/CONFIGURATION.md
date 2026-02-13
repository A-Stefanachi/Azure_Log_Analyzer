# Configuration Reference

The Log Analyzer uses three YAML configuration files in the `config/` directory. All files are validated at startup by Pydantic models — invalid values produce a clear error message before any analysis begins.

| File | Purpose |
|------|---------|
| `config/settings.yaml` | Global application settings (logging, output, business hours) |
| `config/adf_config.yaml` | Azure Data Factory source definition, columns, SLA, and cost parameters |
| `config/dbr_config.yaml` | Databricks source definition, columns, triggers, identity rules, and cost parameters |

---

## `config/settings.yaml` — Global Settings

```yaml
log_level: INFO
duckdb_log_path: logs/app_logs.duckdb
output_dir: reports/
filename_template: "{source_type}_KPI_Report_{environment}_{timestamp}.xlsx"

business_hours:
  start: 7
  end: 19
  weekdays_only: true
```

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `log_level` | string | `"INFO"` | Loguru log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `duckdb_log_path` | string | `"logs/app_logs.duckdb"` | Path to the persistent DuckDB log database |
| `output_dir` | string | `"reports/"` | Directory where Excel reports are written |
| `filename_template` | string | see above | Report filename template. Available placeholders: `{source_type}`, `{environment}`, `{timestamp}` |
| `business_hours.start` | int | `7` | Business hours start (24h format, UTC) |
| `business_hours.end` | int | `19` | Business hours end (24h format, UTC) |
| `business_hours.weekdays_only` | bool | `true` | If `true`, weekends are always considered off-hours |

---

## `config/adf_config.yaml` — Azure Data Factory

### `source` — Data Source

```yaml
source:
  type: adf
  file_pattern: "input/ADF_*.csv"
  delimiter: ","
```

| Field | Required | Description |
|-------|----------|-------------|
| `type` | Yes | Must be `adf` |
| `file_pattern` | Yes | Glob pattern for input CSV files |
| `delimiter` | Yes | CSV delimiter character |

### `columns` — Column Mapping

Maps logical column names to the physical CSV header names from your Log Analytics export.

```yaml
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
  failure_type: "FailureType"
  parameters: "Parameters"
  predecessors: "Predecessors"
```

| Logical Name | Required | Description |
|-------------|----------|-------------|
| `timestamp` | Yes | Main timestamp column |
| `timestamp_format` | Yes | Python `strftime` format for parsing the timestamp |
| `run_id` | Yes | Pipeline run identifier |
| `pipeline_name` | Yes | Pipeline name |
| `status` | Yes | Run status (Succeeded, Failed, InProgress) |
| `start_time` | Yes | Run start timestamp |
| `end_time` | Yes | Run end timestamp |
| `resource_id` | Yes | Azure resource ID (used to extract resource name, group, environment) |
| `tags` | No | Resource tags JSON string |
| `failure_type` | No | ADF failure classification |
| `parameters` | No | Pipeline parameters JSON |
| `predecessors` | No | Upstream dependency info |

> **Tip:** If your Log Analytics export has different header names, update the *values* in this section to match. The *keys* (left side) must stay the same.

### `status_mapping` — Status Classification

Maps raw status strings from the CSV to the analyzer's internal categories.

```yaml
status_mapping:
  success:
    - "Succeeded"
  failed:
    - "Failed"
  in_progress:
    - "InProgress"
```

### `environment_keywords` — Environment Detection

The analyzer scans the resource ID and file name for these keywords to auto-detect the environment (e.g. PRD, DEV).

```yaml
environment_keywords:
  - "DEV"
  - "PRD"
  - "PROD"
  - "ACC"
  - "TST"
  - "TEST"
  - "UAT"
```

### `sla` — SLA Thresholds

```yaml
sla:
  default_minutes: 60
  overrides:
    My_Critical_Pipeline: 30
    My_Nightly_Batch: 120
```

| Field | Type | Description |
|-------|------|-------------|
| `default_minutes` | float | Default SLA threshold in minutes for all pipelines |
| `overrides` | dict | Per-pipeline SLA thresholds (pipeline name -> minutes) |

### `cost` — Cost Estimation (ADF)

```yaml
cost:
  enabled: true
  currency: "EUR"
  region: "westeurope"
  # exchange_rate: 0.92       # Omit to auto-fetch from ECB
  adf_default_diu: 4
  adf_activities_per_pipeline: 8
  adf_data_movement_fraction: 0.5
  adf_use_managed_vnet: false
  adf_external_activity_fraction: 0.0
  adf_inactive_pipeline_count: 20
```

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `enabled` | bool | `false` | Enable cost estimation |
| `currency` | string | `"USD"` | Report currency (e.g. `"EUR"`, `"GBP"`, `"USD"`) |
| `region` | string | `"westeurope"` | Azure region for pricing lookup |
| `exchange_rate` | float or omit | `null` (auto) | **Omit** to auto-fetch from the ECB daily rate. Set an explicit float to use a manual override |
| `adf_default_diu` | int | `4` | Default Data Integration Units per activity |
| `adf_activities_per_pipeline` | int | `3` | Average number of activities per pipeline run |
| `adf_data_movement_fraction` | float | `0.0` | Fraction of activities that are data movement (0.0 - 1.0) |
| `adf_use_managed_vnet` | bool | `false` | Whether to use Managed VNet pricing tier |
| `adf_external_activity_fraction` | float | `0.0` | Fraction of activities that are external (e.g. HDInsight, SSIS) |
| `adf_inactive_pipeline_count` | int | `0` | Number of inactive pipelines to include in monthly monitoring cost |

---

## `config/dbr_config.yaml` — Databricks

### `source` — Data Source

```yaml
source:
  type: dbr
  file_pattern: "input/DBR_*.csv"
  delimiter: ","
```

### `columns` — Column Mapping

```yaml
columns:
  timestamp: "TimeGenerated [UTC]"
  timestamp_format: "%m/%d/%Y, %I:%M:%S.%f %p"
  resource_id: "_ResourceId"
  request_params: "RequestParams"
  action_name: "ActionName"
  user_agent: "UserAgent"
```

| Logical Name | Required | Description |
|-------------|----------|-------------|
| `timestamp` | Yes | Main timestamp column |
| `timestamp_format` | Yes | Python `strftime` format for parsing the timestamp |
| `resource_id` | Yes | Azure resource ID |
| `request_params` | Yes | JSON column containing job run details |
| `action_name` | Yes | Databricks audit action (e.g. `runStart`, `runSucceeded`) |
| `user_agent` | Yes | User agent string (used to identify ADF-triggered runs) |

### `action_mapping` — Action Classification

Maps Databricks audit log action names to internal run lifecycle events.

```yaml
action_mapping:
  start: "runStart"
  success: "runSucceeded"
  failed: "runFailed"
  submit: "submitRun"
```

### `trigger_rules` — Trigger Filtering

Controls how jobs are classified by their trigger source.

```yaml
trigger_rules:
  exclude:
    - "WebUI"
  adf_identifier: "AzureDataFactory"
  adf_run_prefix: "ADF_"
  exclude_unnamed_jobs: true
```

| Field | Type | Description |
|-------|------|-------------|
| `exclude` | list | User agent substrings to exclude (e.g. manual WebUI runs) |
| `adf_identifier` | string | Substring in user agent that identifies ADF-triggered runs |
| `adf_run_prefix` | string | Prefix added to ADF-triggered job names |
| `exclude_unnamed_jobs` | bool | If `true`, jobs without a name in `request_params` are excluded |

### `identity_rules` — Identity Filtering

Distinguishes human users from service principals in audit logs.

```yaml
identity_rules:
  column: "Identity"
  email_field: "email"
  exclude_user_emails: false
  user_patterns:
    - "^[a-zA-Z].*\\.[a-zA-Z].*@"
  service_principal_patterns:
    - "^[0-9a-f]{8}-"
```

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `column` | string | `"Identity"` | CSV column containing identity data |
| `email_field` | string | `"email"` | JSON key within the identity column |
| `exclude_user_emails` | bool | `true` | If `true`, exclude rows matching human user patterns |
| `user_patterns` | list | `["^[a-zA-Z].*\\.[a-zA-Z].*@"]` | Regex patterns identifying human users |
| `service_principal_patterns` | list | `["^[0-9a-f]{8}-"]` | Regex patterns identifying service principals |

### `cost` — Cost Estimation (Databricks)

```yaml
cost:
  enabled: true
  currency: "EUR"
  region: "westeurope"
  # exchange_rate: 0.92       # Omit to auto-fetch from ECB
  dbr_tier: "premium"
  dbr_avg_dbu_per_hour: 4.0
  dbr_vm_cost_per_dbu_hour: 0.25
  dbr_interactive_daily_uptime_hours: 4.0
```

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `enabled` | bool | `false` | Enable cost estimation |
| `currency` | string | `"USD"` | Report currency |
| `region` | string | `"westeurope"` | Azure region for pricing lookup |
| `exchange_rate` | float or omit | `null` (auto) | Omit to auto-fetch from ECB. Set explicitly to override |
| `dbr_tier` | string | `"standard"` | Databricks pricing tier (`"standard"`, `"premium"`, `"enterprise"`) |
| `dbr_avg_dbu_per_hour` | float | `4.0` | Average DBU consumption per hour per job |
| `dbr_vm_cost_per_dbu_hour` | float | `0.35` | VM cost per DBU-hour (used alongside API-fetched DBU rate) |
| `dbr_dbu_overrides` | dict | `{}` | Per-job DBU overrides (job name -> DBU/hour) |
| `dbr_interactive_daily_uptime_hours` | float | `0.0` | Average daily uptime hours for interactive clusters (adds fixed daily cost) |

---

## Customization Checklist

Before running the analyzer on your own data, review these fields:

- [ ] **`source.file_pattern`** — must match your CSV filenames (`input/ADF_*.csv`, `input/DBR_*.csv`)
- [ ] **`columns.*`** — must match your Log Analytics export column headers exactly
- [ ] **`columns.timestamp_format`** — must match the date format in your CSV
- [ ] **`cost.region`** — must match the Azure region of your resources (e.g. `westeurope`, `eastus`)
- [ ] **`cost.currency`** — your preferred reporting currency
- [ ] **`sla.default_minutes`** — your organization's SLA threshold
- [ ] **`status_mapping`** — verify the raw status strings match your export
- [ ] **`environment_keywords`** — add any custom environment tags your organization uses

---

[Back to README](../README.md) | [Installation Guide](INSTALLATION.md) | [Development Guide](DEVELOPMENT.md)
