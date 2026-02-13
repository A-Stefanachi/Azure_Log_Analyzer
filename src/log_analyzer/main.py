"""CLI entry point for the Log Analyzer."""

import shutil
from pathlib import Path

import typer
from loguru import logger
from rich.panel import Panel
from rich.table import Table

from log_analyzer.adf_analyzer import AdfAnalyzer
from log_analyzer.classes import (
    AnalysisSummary,
    Analyzer,
    ExchangeRateResult,
    PipelineCost,
    PipelineKPI,
)
from log_analyzer.config_loader import load_settings, load_source_config
from log_analyzer.cost_estimator import estimate_adf_costs, estimate_dbr_costs
from log_analyzer.dbr_analyzer import DbrAnalyzer
from log_analyzer.ecb_client import fetch_ecb_rate
from log_analyzer.excel_exporter import export_report
from log_analyzer.log_engine import console, setup_logging
from log_analyzer.pricing_client import (
    _DEFAULT_ADF_RATES,
    _DEFAULT_DBR_RATES,
    AzureRetailPricingClient,
)

app = typer.Typer(
    name="log-analyzer",
    help="KPI analysis for Azure Data Factory and Databricks pipeline logs.",
    no_args_is_help=True,
)

ANALYZER_REGISTRY: dict[str, type] = {
    "adf": AdfAnalyzer,
    "dbr": DbrAnalyzer,
}

# Default config paths
_DEFAULT_ADF_CONFIG = Path("config/adf_config.yaml")
_DEFAULT_DBR_CONFIG = Path("config/dbr_config.yaml")
_DEFAULT_SETTINGS = Path("config/settings.yaml")
_CACHE_DIR = Path(".cache")


def _flush_cache() -> None:
    """Remove all cached API responses so fresh data is fetched every run."""
    if _CACHE_DIR.exists():
        shutil.rmtree(_CACHE_DIR)
        logger.debug("Flushed API cache: {}", _CACHE_DIR)


def _estimate_costs(
    source_type: str,
    kpis: list[PipelineKPI],
    source_config: object,
    total_days: int = 0,
) -> tuple[list[PipelineCost] | None, ExchangeRateResult | None]:
    """Fetch pricing rates and estimate costs if cost config is enabled.

    When ``CostConfig.exchange_rate`` is None and currency is not USD,
    the exchange rate is fetched automatically from the ECB public API.

    Args:
        source_type: "adf" or "dbr".
        kpis: Computed pipeline KPIs.
        source_config: Validated SourceConfig with optional cost block.
        total_days: Number of days in the analysis period.

    Returns:
        Tuple of (costs, ecb_result).  Both may be None when cost
        estimation is disabled or pricing data is unavailable.
    """
    cost_config = getattr(source_config, "cost", None)
    if cost_config is None or not cost_config.enabled:
        return None, None

    # Always fetch fresh pricing and exchange rate data
    _flush_cache()

    # --- Resolve exchange rate ---
    ecb_result: ExchangeRateResult | None = None

    if cost_config.exchange_rate is None and cost_config.currency.upper() != "USD":
        ecb_result = fetch_ecb_rate(cost_config.currency)
        if ecb_result is not None:
            cost_config = cost_config.model_copy(
                update={"exchange_rate": ecb_result.rate}
            )
            logger.info(
                "ECB rate: 1 USD = {} {} (date: {})",
                ecb_result.rate,
                ecb_result.target_currency,
                ecb_result.ecb_date,
            )
        else:
            logger.warning("ECB API unreachable; defaulting exchange_rate to 1.0")
            cost_config = cost_config.model_copy(update={"exchange_rate": 1.0})
    elif cost_config.exchange_rate is not None:
        logger.info("Using manual exchange_rate: {}", cost_config.exchange_rate)
    else:
        # currency == USD, no conversion needed
        cost_config = cost_config.model_copy(update={"exchange_rate": 1.0})

    logger.info("Cost estimation enabled — fetching Azure Retail Prices")

    with AzureRetailPricingClient(
        region=cost_config.region,
    ) as client:
        if source_type == "adf":
            rates = client.get_adf_rates(
                use_managed_vnet=cost_config.adf_use_managed_vnet,
            )
            if rates is None:
                logger.warning("Using fallback ADF rates (API unreachable)")
                rates = _DEFAULT_ADF_RATES
            costs = estimate_adf_costs(kpis, rates, cost_config, total_days=total_days)
            return costs, ecb_result

        if source_type == "dbr":
            rates = client.get_dbr_rates(tier=cost_config.dbr_tier)
            if rates is None:
                logger.warning("Using fallback DBR rates (API unreachable)")
                rates = _DEFAULT_DBR_RATES.get(
                    cost_config.dbr_tier, _DEFAULT_DBR_RATES["standard"]
                )
            costs = estimate_dbr_costs(kpis, rates, cost_config, total_days=total_days)
            return costs, ecb_result

    return None, None


def _run_single_analysis(
    config_path: Path,
    settings_path: Path,
) -> tuple[AnalysisSummary, list[PipelineKPI], str] | None:
    """Run analysis for a single source config.

    Args:
        config_path: Path to the source config YAML.
        settings_path: Path to the global settings YAML.

    Returns:
        Tuple of (summary, kpis, output_path), or None on failure.
    """
    settings = load_settings(settings_path)
    setup_logging(settings)

    source_config = load_source_config(config_path)
    source_type = source_config.source["type"]
    logger.info("Source type: {}", source_type)

    analyzer_cls = ANALYZER_REGISTRY.get(source_type)
    if analyzer_cls is None:
        console.print(
            f"[bold red]Unknown source type: {source_type}[/bold red]. "
            f"Available: {', '.join(ANALYZER_REGISTRY.keys())}"
        )
        return None

    analyzer: Analyzer = analyzer_cls(source_config)

    with console.status(f"[bold green]Loading {source_type.upper()} data..."):
        df = analyzer.load(source_config.source["file_pattern"])

    with console.status(f"[bold green]Parsing {source_type.upper()} logs..."):
        parsed = analyzer.parse(df)

    with console.status(f"[bold green]Computing {source_type.upper()} KPIs..."):
        kpis = analyzer.compute_metrics(parsed)

    summary = analyzer.get_summary()

    # Estimate costs (optional, based on config)
    costs: list[PipelineCost] | None = None
    ecb_result: ExchangeRateResult | None = None
    with console.status(f"[bold green]Estimating {source_type.upper()} costs..."):
        costs, ecb_result = _estimate_costs(
            source_type, kpis, source_config, total_days=summary.total_days
        )

    # Resolve currency from cost config or default to USD
    currency = "USD"
    if source_config.cost and source_config.cost.currency:
        currency = source_config.cost.currency

    with console.status(f"[bold green]Generating {source_type.upper()} report..."):
        output_path = export_report(
            summary,
            kpis,
            settings.output_dir,
            settings.filename_template,
            costs=costs,
            currency=currency,
            exchange_rate_info=ecb_result,
        )

    return summary, kpis, output_path


@app.command()
def analyze(
    config_path: Path = typer.Argument(
        ...,
        help="Path to the source config YAML (e.g. config/adf_config.yaml).",
        exists=True,
    ),
    settings_path: Path = typer.Option(
        _DEFAULT_SETTINGS,
        "--settings",
        "-s",
        help="Path to the global settings YAML.",
    ),
) -> None:
    """Analyze a single source and generate its KPI Excel report."""
    console.print(
        Panel("[bold]Log Analyzer[/bold]", subtitle="Pipeline KPI Report Generator")
    )

    result = _run_single_analysis(config_path, settings_path)
    if result is None:
        raise typer.Exit(code=1)

    summary, kpis, output_path = result
    _print_summary(summary, kpis, output_path)


@app.command(name="analyze-all")
def analyze_all(
    adf_config: Path = typer.Option(
        _DEFAULT_ADF_CONFIG,
        "--adf-config",
        help="Path to the ADF config YAML.",
    ),
    dbr_config: Path = typer.Option(
        _DEFAULT_DBR_CONFIG,
        "--dbr-config",
        help="Path to the DBR config YAML.",
    ),
    settings_path: Path = typer.Option(
        _DEFAULT_SETTINGS,
        "--settings",
        "-s",
        help="Path to the global settings YAML.",
    ),
) -> None:
    """Run both ADF and DBR analyses and generate separate reports."""
    console.print(
        Panel(
            "[bold]Log Analyzer — Full Run[/bold]",
            subtitle="ADF + Databricks KPI Reports",
        )
    )

    configs = [
        ("ADF", adf_config),
        ("DBR", dbr_config),
    ]

    results: list[tuple[str, AnalysisSummary, list[PipelineKPI], str]] = []

    for label, config_path in configs:
        if not config_path.exists():
            console.print(
                f"[bold yellow]Skipping {label}:[/bold yellow] {config_path} not found"
            )
            continue

        console.print(f"\n[bold cyan]{'=' * 50}[/bold cyan]")
        console.print(f"[bold cyan] {label} Analysis[/bold cyan]")
        console.print(f"[bold cyan]{'=' * 50}[/bold cyan]\n")

        result = _run_single_analysis(config_path, settings_path)
        if result is None:
            console.print(f"[bold red]{label} analysis failed.[/bold red]")
            continue

        summary, kpis, output_path = result
        results.append((label, summary, kpis, output_path))
        _print_summary(summary, kpis, output_path)

    if not results:
        console.print("[bold red]No analyses completed.[/bold red]")
        raise typer.Exit(code=1)

    # Final combined summary
    console.print(f"\n[bold green]{'=' * 50}[/bold green]")
    console.print("[bold green] All reports generated successfully[/bold green]")
    console.print(f"[bold green]{'=' * 50}[/bold green]\n")

    for label, _, _, output_path in results:
        console.print(f"  [bold]{label}:[/bold] {output_path}")

    console.print()


def _print_summary(
    summary: AnalysisSummary,
    kpis: list[PipelineKPI],
    output_path: str,
) -> None:
    """Print a rich summary table to the console."""
    table = Table(title=f"{summary.source_type.upper()} Analysis Complete")
    table.add_column("Metric", style="bold")
    table.add_column("Value", justify="right")

    table.add_row("Environment", summary.environment)
    table.add_row("Resource", summary.resource_name)
    table.add_row("Period", f"{summary.date_start} to {summary.date_end}")
    table.add_row("Total Days", str(summary.total_days))
    table.add_row("Pipelines / Triggers", str(summary.total_pipelines))
    table.add_row("Total Executions", str(summary.total_executions))
    table.add_row("Total Failed", str(sum(k.sum_failed for k in kpis)))
    table.add_row("Total Succeeded", str(sum(k.sum_success for k in kpis)))

    avg_fail_rate = sum(k.sum_failed for k in kpis) / max(
        sum(k.sum_failed + k.sum_success for k in kpis), 1
    )
    table.add_row("Overall Failure Rate", f"{avg_fail_rate:.1%}")
    table.add_row("Report", output_path)

    console.print()
    console.print(table)
    console.print()


if __name__ == "__main__":
    app()
