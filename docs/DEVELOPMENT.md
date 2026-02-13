# Development Guide

How to set up a development environment, run tests, and contribute to the project.

---

## Dev Install

```bash
# Clone and install (includes dev dependencies: pytest, ruff, pre-commit)
git clone https://github.com/A-Stefanachi/Azure_Log_Analyzer.git
cd "Log Analyzer"
poetry install

# Set up pre-commit hooks
poetry run pre-commit install
```

This installs the same dependencies as a regular install, plus the `dev` group defined in `pyproject.toml`:

- **pytest** + **pytest-cov** — testing framework and coverage
- **ruff** — fast Python linter
- **pre-commit** — Git hook manager

---

## Running Tests

The project uses **pytest** with tests in the `tests/` directory and source in `src/`.

```bash
# Run the full test suite
poetry run pytest

# Run with verbose output
poetry run pytest -v

# Run a single test file
poetry run pytest tests/test_ecb_client.py -v

# Stop on first failure
poetry run pytest -x

# Run tests matching a keyword
poetry run pytest -k "cost_analysis"

# Run with coverage report
poetry run pytest --cov=log_analyzer --cov-report=term-missing
```

### Test Configuration

Test settings are defined in `pyproject.toml`:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]
```

- `testpaths` — pytest looks for tests in `tests/`
- `pythonpath` — `src/` is added to the Python path so `import log_analyzer` works without installing

### Test Structure

Tests follow the **AAA** pattern (Arrange, Act, Assert) and are named:

```
test_<function>_<condition>_<expected_result>
```

Shared fixtures live in `tests/conftest.py`.

---

## Pre-commit Hooks

Three hooks run automatically on every `git commit`:

| Hook | Tool | What It Does |
|------|------|-------------|
| **black format** | [Black](https://black.readthedocs.io/) | Auto-formats code to 88-char line length |
| **isort imports** | [isort](https://pycqa.github.io/isort/) | Sorts imports (Black-compatible profile) |
| **ruff lint** | [Ruff](https://docs.astral.sh/ruff/) | Fast linter with auto-fix |

### Manual Run

```bash
# Run all hooks on all files
poetry run pre-commit run --all-files

# Run a specific hook
poetry run pre-commit run black --all-files
```

### Configuration

- **Black:** `pyproject.toml` -> `[tool.black]` (line-length: 88, target: py311)
- **isort:** `pyproject.toml` -> `[tool.isort]` (profile: black, line-length: 88)
- **Ruff:** `pyproject.toml` -> `[tool.ruff]` (line-length: 88, target: py311)
- **Hook versions:** `.pre-commit-config.yaml`

---

## Project Layout

```
src/log_analyzer/
├── __init__.py              # Package init
├── main.py                  # CLI entry point (Typer app with 'analyze' and 'analyze-all' commands)
├── adf_analyzer.py          # ADF log loading, parsing, KPI computation
├── dbr_analyzer.py          # Databricks audit log loading, parsing, KPI computation
├── cost_estimator.py        # Per-pipeline cost estimation (ADF + DBR models)
├── pricing_client.py        # Azure Retail Prices API client with caching
├── ecb_client.py            # ECB exchange rate API client with daily caching
├── excel_exporter.py        # Excel report generation (11 sheets, charts, formatting)
├── charts.py                # Matplotlib chart generators (failure rate, duration, SLA, etc.)
├── classes.py               # Pydantic models, Protocol definition, enums
├── functions.py             # Shared utilities (risk scoring, KPI helpers, environment detection)
├── config_loader.py         # YAML config loading + Pydantic validation
└── log_engine.py            # Loguru setup with DuckDB sink + Rich console

tests/
├── conftest.py              # Shared fixtures (sample CSVs, configs, KPIs)
├── test_adf_analyzer.py     # ADF analyzer tests
├── test_dbr_analyzer.py     # Databricks analyzer tests
├── test_cost_estimator.py   # Cost estimation tests
├── test_pricing_client.py   # Pricing API client tests
├── test_ecb_client.py       # ECB client tests
├── test_excel_exporter.py   # Excel report generation tests
├── test_charts.py           # Chart generation tests
├── test_classes.py          # Pydantic model tests
├── test_functions.py        # Utility function tests
├── test_risk_matrix.py      # Risk scoring tests
└── test_config_loader.py    # Config loading tests

config/
├── settings.yaml            # Global settings (see CONFIGURATION.md)
├── adf_config.yaml          # ADF source config
└── dbr_config.yaml          # Databricks source config
```

---

## Adding a New Analyzer

The project uses a **Protocol** pattern to support multiple log sources. To add a new analyzer:

1. **Define the Protocol compliance.** Your analyzer must implement the `Analyzer` protocol from `src/log_analyzer/classes.py`:

```python
@runtime_checkable
class Analyzer(Protocol):
    def load(self, file_pattern: str) -> pd.DataFrame: ...
    def parse(self, df: pd.DataFrame) -> pd.DataFrame: ...
    def compute_metrics(self, df: pd.DataFrame) -> list[PipelineKPI]: ...
    def get_summary(self) -> AnalysisSummary: ...
```

2. **Create the analyzer module** in `src/log_analyzer/` (e.g. `synapse_analyzer.py`).

3. **Register it** in the `ANALYZER_REGISTRY` dict in `src/log_analyzer/main.py`:

```python
from log_analyzer.synapse_analyzer import SynapseAnalyzer

ANALYZER_REGISTRY: dict[str, type] = {
    "adf": AdfAnalyzer,
    "dbr": DbrAnalyzer,
    "synapse": SynapseAnalyzer,  # new
}
```

4. **Create a config file** (e.g. `config/synapse_config.yaml`) following the same structure as the existing configs.

5. **Write tests** in `tests/test_synapse_analyzer.py`.

---

[Back to README](../README.md) | [Installation Guide](INSTALLATION.md) | [Configuration Reference](CONFIGURATION.md)
