# Log Analyzer

KPI analysis, risk scoring, and cost estimation for **Azure Data Factory** and **Databricks** pipeline logs.

Export your pipeline run logs from Azure Log Analytics, point this tool at the CSVs, and get a comprehensive, presentation-ready Excel report.

## Data Privacy & Security

> **This tool processes all data locally. No pipeline data, log contents,
> or personally identifiable information (PII) ever leaves your machine.**

### What stays local

- **Input CSV files** are read from `input/` and never uploaded anywhere
- **Generated Excel reports** are written to `reports/` on the local filesystem
- **Application logs** are stored in a local DuckDB database (`logs/`)
- **All KPI computation, risk scoring, and cost estimation** runs entirely on your machine

### Outbound network calls

The tool makes exactly **two optional outbound HTTP requests**, both to public,
unauthenticated APIs. No authentication tokens, pipeline names, resource
identifiers, or any proprietary data is included in these requests:

| Endpoint | Data Sent | Purpose |
|----------|-----------|---------|
| `prices.azure.com` (Microsoft) | Azure region + service name (e.g. "westeurope", "Data Factory v2") | Fetch current pay-as-you-go pricing |
| `data-api.ecb.europa.eu` (ECB) | Currency code (e.g. "EUR") | Fetch daily exchange rate |

Both responses are cached locally in `.cache/` for 24 hours. If the network is
unavailable, the tool falls back to built-in default rates and continues offline.

Cost estimation can be disabled entirely by setting `cost.enabled: false` in the
source config, which eliminates all outbound network activity.

### GDPR / DSGVO compliance note

Since no personal data or company data is transmitted externally, this tool does
not trigger data-processing obligations under the EU General Data Protection
Regulation (GDPR / DSGVO). The CSV log data remains under your full control on
your own infrastructure at all times.

> **Disclaimer:** This section is provided for informational purposes and does
> not constitute legal advice. Consult your Data Protection Officer (DPO) or
> legal department for a formal assessment specific to your organization.

## Features

- **15 per-pipeline KPIs** -- failure rate, P50/P90/P99 duration, MTTR, failure streaks, SLA compliance, peak hour, and more
- **ISO 31000 risk matrix** -- weighted likelihood x impact scoring with 5 sub-factors per pipeline
- **Cost estimation** -- live Azure Retail Prices API with ADF orchestration/data movement/external activity breakdown and Databricks DBU + VM cost modeling (job and interactive clusters)
- **ECB exchange rates** -- auto-fetched daily from the European Central Bank for non-USD currencies
- **11-sheet Excel report** with embedded Matplotlib charts, conditional formatting, navigation links, and auto-fitted columns
- **Daily API caching** -- pricing and exchange rate data cached locally for one day to minimize API calls

## Quick Start

```bash
# 1. Clone and install
git clone https://github.com/A-Stefanachi/Azure_Log_Analyzer.git && cd Azure_Log_Analyzer
poetry install

# 2. Place your CSV exports in input/
mkdir input
# Copy ADF_*.csv and/or DBR_*.csv into input/

# 3. Run analysis
poetry run log-analyzer analyze config/adf_config.yaml

# 4. Find your report in reports/
```

> For detailed installation steps and how to export CSVs from Azure, see [docs/INSTALLATION.md](docs/INSTALLATION.md).

## Project Structure

```
Log Analyzer/
├── config/
│   ├── adf_config.yaml          # ADF source configuration
│   ├── dbr_config.yaml          # Databricks source configuration
│   └── settings.yaml            # Global app settings
├── docs/
│   ├── INSTALLATION.md          # Full install guide
│   ├── CONFIGURATION.md         # Config reference
│   └── DEVELOPMENT.md           # Dev setup & testing
├── input/                       # CSV log files (gitignored)
├── reports/                     # Generated Excel reports (gitignored)
├── src/log_analyzer/
│   ├── main.py                  # CLI entry point (Typer)
│   ├── adf_analyzer.py          # ADF log parser + KPI computation
│   ├── dbr_analyzer.py          # Databricks audit log parser + KPIs
│   ├── cost_estimator.py        # Cost estimation (ADF + DBR)
│   ├── pricing_client.py        # Azure Retail Prices API client
│   ├── ecb_client.py            # ECB exchange rate client
│   ├── excel_exporter.py        # Excel report generation
│   ├── charts.py                # Matplotlib chart generators
│   ├── classes.py               # Pydantic models & Protocol
│   ├── functions.py             # Shared utilities + risk scoring
│   ├── config_loader.py         # YAML loading + validation
│   └── log_engine.py            # Loguru + DuckDB logging
├── tests/                       # 241 pytest tests
├── pyproject.toml               # Poetry config & dependencies
└── .pre-commit-config.yaml      # Black, isort, Ruff hooks
```

## Architecture

```mermaid
flowchart LR
    CSV["CSV Logs<br>input/"]
    Config["YAML Config<br>config/"]
    CLI["CLI<br>main.py"]
    Analyzer["Analyzer<br>ADF / DBR"]
    KPIs["KPIs +<br>Risk Scores"]
    CostEst["Cost<br>Estimator"]
    Exporter["Excel<br>Exporter"]
    Report["Excel Report<br>reports/"]
    AzureAPI["Azure Retail<br>Prices API"]
    ECB["ECB Exchange<br>Rate API"]
    Cache[".cache/"]

    CSV --> CLI
    Config --> CLI
    CLI --> Analyzer
    Analyzer --> KPIs
    KPIs --> CostEst
    KPIs --> Exporter
    CostEst --> Exporter
    Exporter --> Report
    AzureAPI --> CostEst
    ECB --> CostEst
    AzureAPI -.->|cached| Cache
    ECB -.->|cached| Cache
```

## Excel Report Sheets

| Sheet | Description |
|-------|-------------|
| **Summary** | Dashboard with resource info, key metrics, risk gauge, and navigation links |
| **Risk Matrix** | ISO 31000 likelihood x impact grid with risk register table |
| **KPI Details** | Full KPI table (19 columns) for every pipeline/trigger |
| **Cost Analysis** | Per-pipeline cost breakdown with yearly projections and ECB rate disclaimer |
| **Top Longest Running** | Pipelines ranked by average duration |
| **Top Failing** | Pipelines ranked by failure rate |
| **SLA Breaches** | Pipelines exceeding SLA thresholds |
| **Cluster Usage** | Interactive vs job cluster distribution (Databricks only) |
| **Charts** | Failure rate, duration, SLA donut, peak hour, and volume charts |
| **Cost Distribution** | Cost distribution chart across pipelines |
| **Definitions** | Glossary of all KPI metrics with interpretation guidance |

## CLI Commands

```bash
# Analyze a single source
poetry run log-analyzer analyze config/adf_config.yaml
poetry run log-analyzer analyze config/dbr_config.yaml

# Analyze both ADF and Databricks in one run
poetry run log-analyzer analyze-all

# Custom config paths
poetry run log-analyzer analyze-all \
    --adf-config path/to/adf.yaml \
    --dbr-config path/to/dbr.yaml \
    --settings path/to/settings.yaml
```

## Documentation

| Document | Description |
|----------|-------------|
| [Installation Guide](docs/INSTALLATION.md) | Prerequisites, step-by-step install, Azure data export, troubleshooting |
| [Configuration Reference](docs/CONFIGURATION.md) | Full YAML config reference for all three config files |
| [Development Guide](docs/DEVELOPMENT.md) | Dev setup, running tests, pre-commit hooks, project layout |
