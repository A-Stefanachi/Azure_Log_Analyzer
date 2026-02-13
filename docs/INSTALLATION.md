# Installation Guide

Step-by-step instructions to get the Log Analyzer running on any machine.

> **Data stays local.** This tool processes all CSV data on your machine. No pipeline data or PII is ever transmitted externally. See the [Data Privacy & Security](../README.md#data-privacy--security) section in the README for full details.

---

## Prerequisites

| Tool | Minimum Version | Check Command | Download |
|------|----------------|---------------|----------|
| **Python** | 3.11+ | `python --version` | [python.org/downloads](https://www.python.org/downloads/) |
| **Poetry** | 1.7+ | `poetry --version` | [python-poetry.org/docs/#installation](https://python-poetry.org/docs/#installation) |
| **Git** | any | `git --version` | [git-scm.com](https://git-scm.com/) |

### Installing Poetry

If you don't have Poetry yet, the recommended install methods are:

```bash
# Option A: via pipx (recommended)
pipx install poetry

# Option B: official installer (Linux / macOS)
curl -sSL https://install.python-poetry.org | python3 -

# Option B: official installer (Windows PowerShell)
(Invoke-WebRequest -Uri https://install.python-poetry.org -UseBasicParsing).Content | python -
```

After install, confirm it works:

```bash
poetry --version
# Poetry (version 1.x.x)
```

---

## Installation Steps

### 1. Clone the Repository

```bash
git clone https://github.com/A-Stefanachi/Azure_Log_Analyzer.git
cd "Log Analyzer"
```

### 2. Install Dependencies

Poetry reads `pyproject.toml` and installs all runtime and dev dependencies into an isolated virtualenv:

```bash
poetry install
```

This also registers the `log-analyzer` CLI command (defined in `pyproject.toml` under `[tool.poetry.scripts]`).

### 3. Activate the Virtual Environment

You have two options:

```bash
# Option A: spawn a shell inside the venv
poetry shell

# Option B: prefix every command with 'poetry run'
poetry run log-analyzer --help
```

### 4. Verify the CLI

```bash
log-analyzer --help
```

Expected output:

```
 Usage: log-analyzer [OPTIONS] COMMAND [ARGS]...

 KPI analysis for Azure Data Factory and Databricks pipeline logs.

Options:
  --help  Show this message and exit.

Commands:
  analyze      Analyze a single source and generate its KPI Excel report.
  analyze-all  Run both ADF and DBR analyses and generate separate reports.
```

---

## Prepare Input Data

The analyzer reads CSV files exported from **Azure Log Analytics**. Place them in the `input/` directory at the project root.

### Exporting ADF Pipeline Run Logs

1. Open the [Azure Portal](https://portal.azure.com)
2. Navigate to your **Log Analytics workspace** linked to your Data Factory
3. Go to **Logs** (left sidebar)
4. Paste the following Kusto query:

```kusto
ADFPipelineRun
| where _ResourceId contains "your-data-factory-name"
```

> **Important:** Replace `your-data-factory-name` with the name of your specific Data Factory resource. A single Log Analytics workspace may collect logs from multiple Data Factories — this filter ensures you export data for only the one you want to analyze.

5. Set the **Time range** at the top of the query editor to **Custom** and select your desired date range

> **Recommendation:** A **1-year window** gives the best results. Longer periods produce more statistically meaningful KPIs (failure rates, percentiles, MTTR, seasonal patterns) and more accurate yearly cost projections. Shorter windows (e.g. 30 days) are fine for a quick snapshot but may miss intermittent failures and seasonal trends.

6. Click **Run**
7. Click **Export** -> **Export to CSV - all columns**
8. Rename the downloaded file to match the pattern `ADF_*.csv` (e.g. `ADF_PRD.csv`)
9. Place it in the `input/` directory

### Exporting Databricks Audit Logs

1. Open the [Azure Portal](https://portal.azure.com)
2. Navigate to your **Log Analytics workspace** linked to your Databricks workspace
3. Go to **Logs**
4. Paste the following Kusto query:

```kusto
DatabricksJobs
| where _ResourceId contains "your-databricks-workspace-name"
```

> **Important:** Replace `your-databricks-workspace-name` with the name of your specific Databricks workspace. This ensures you export logs for only that workspace, not every Databricks resource connected to the same Log Analytics workspace.

5. Set the **Time range** to **Custom** and select your desired date range (1 year recommended)
6. Click **Run**
7. Click **Export** -> **Export to CSV - all columns**
8. Rename the downloaded file to match the pattern `DBR_*.csv` (e.g. `DBR_PRD.csv`)
9. Place it in the `input/` directory

### Directory Layout After Export

```
Log Analyzer/
└── input/
    ├── ADF_PRD.csv
    ├── ADF_DEV.csv      (optional)
    ├── DBR_PRD.csv
    └── DBR_DEV.csv      (optional)
```

> The `input/` directory is gitignored. Your data stays local.

---

## Run Your First Analysis

```bash
# Analyze ADF logs
log-analyzer analyze config/adf_config.yaml

# Analyze Databricks logs
log-analyzer analyze config/dbr_config.yaml

# Analyze both in one run
log-analyzer analyze-all
```

Check the `reports/` directory for your generated Excel report.

---

## Troubleshooting

| Problem | Cause | Solution |
|---------|-------|----------|
| `ModuleNotFoundError: No module named 'log_analyzer'` | Dependencies not installed or virtualenv not active | Run `poetry install` then `poetry shell` |
| `FileNotFoundError` | Input CSV missing | Verify your CSV files are in `input/` and filenames match `file_pattern` in the config |
| `No files matching pattern 'input/ADF_*.csv'` | Filename mismatch | Rename your CSV to match the glob pattern (e.g. `ADF_PRD.csv`) |
| Azure Pricing API timeout | Network issue or API unavailable | The tool continues with cached or built-in fallback rates |
| ECB exchange rate unavailable | API timeout | Falls back to `exchange_rate: 1.0` (USD). Set a manual rate in config to override |
| `PermissionError` on `reports/` | Directory is read-only | Ensure write permissions on the `reports/` directory |

---

[Back to README](../README.md) | [Configuration Reference](CONFIGURATION.md) | [Development Guide](DEVELOPMENT.md)
