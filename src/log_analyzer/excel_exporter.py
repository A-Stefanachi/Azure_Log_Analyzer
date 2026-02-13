"""Excel report exporter with formatted sheets and conditional formatting."""

from datetime import datetime
from pathlib import Path

from loguru import logger
from openpyxl import Workbook
from openpyxl.drawing.image import Image
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from log_analyzer.charts import (
    create_cost_distribution_chart,
    create_risk_gauge_chart,
    generate_all_charts,
)
from log_analyzer.classes import (
    AnalysisSummary,
    ExchangeRateResult,
    PipelineCost,
    PipelineKPI,
)
from log_analyzer.functions import calc_risk_scores

# ---------- Shared styles ----------

_HEADER_FONT = Font(bold=True, size=12, color="FFFFFF")
_HEADER_FILL = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
_THIN_BORDER = Border(
    left=Side(style="thin"),
    right=Side(style="thin"),
    top=Side(style="thin"),
    bottom=Side(style="thin"),
)
_CENTER = Alignment(horizontal="center")
_LEFT_WRAP = Alignment(horizontal="left", vertical="top", wrap_text=True)

# Minimum / maximum column widths for auto-fit
_MIN_COL_WIDTH = 10
_MAX_COL_WIDTH = 60

# ---------- KPI column definitions ----------

_KPI_COLUMNS: list[tuple[str, str, int, str]] = [
    ("name", "Pipeline / Trigger", 50, ""),
    ("owner", "Owner", 14, ""),
    ("trigger_source", "Trigger Source", 14, ""),
    ("sum_failed", "Failed", 10, "0"),
    ("sum_success", "Succeeded", 12, "0"),
    ("failed_rate", "Failed Rate", 12, "0.00%"),
    ("avg_duration_min", "Avg Duration (min)", 20, "0.00"),
    ("stddev_duration_min", "StdDev (min)", 14, "0.00"),
    ("p50_duration_min", "P50 (min)", 12, "0.00"),
    ("p90_duration_min", "P90 (min)", 12, "0.00"),
    ("p99_duration_min", "P99 (min)", 12, "0.00"),
    ("executions_per_day", "Exec/Day", 10, "0.00"),
    ("max_failure_streak", "Max Fail Streak", 16, "0"),
    ("mttr_minutes", "MTTR (min)", 12, "0.00"),
    ("peak_hour_utc", "Peak Hour (UTC)", 16, "0"),
    ("sla_breach_count", "SLA Breaches", 14, "0"),
    ("sla_compliance_pct", "SLA Compliance %", 16, "0.00"),
    ("cluster_type", "Cluster Type", 16, ""),
    ("interactive_cluster_pct", "Interactive %", 14, "0.00"),
]

# ---------- KPI definitions for the glossary sheet ----------

_KPI_DEFINITIONS: list[tuple[str, str, str]] = [
    ("Failed", "Total unique executions ending in 'Failed' status", "0 = ideal"),
    (
        "Succeeded",
        "Total unique executions ending in 'Succeeded' status",
        "Higher = more activity",
    ),
    (
        "Failed Rate",
        "Ratio of failed to total executions",
        "0% = perfect; >10% = investigate",
    ),
    ("Avg Duration (min)", "Mean execution time in minutes", "Compare to SLA"),
    ("StdDev (min)", "Standard deviation of duration", "High = inconsistent"),
    ("P50 (min)", "Median (50th percentile) execution time", "Typical run duration"),
    ("P90 (min)", "90th percentile execution time", "Worst-case for most runs"),
    ("P99 (min)", "99th percentile execution time", "Outlier detection"),
    ("Exec/Day", "Average executions per active day", "Compare to schedule"),
    (
        "Max Fail Streak",
        "Longest consecutive failure sequence",
        "High = persistent breakage",
    ),
    (
        "MTTR (min)",
        "Mean time from first failure to next success",
        "Lower = faster recovery",
    ),
    ("Peak Hour (UTC)", "UTC hour with most activity", "Scheduling hotspot"),
    ("SLA Breaches", "Number of runs exceeding SLA threshold", "0 = compliant"),
    ("SLA Compliance %", "Percentage of runs within SLA", "100% = fully compliant"),
    (
        "Cluster Type",
        "Most common cluster type: 'existing' (interactive) or 'new' (job cluster)",
        "Job clusters are cheaper than interactive",
    ),
    (
        "Interactive %",
        "Percentage of runs using interactive (existing) clusters",
        "Lower = better cost efficiency",
    ),
]


def _write_header_row(ws, headers: list[str], row: int = 1) -> None:
    """Write a styled header row."""
    for col_idx, header in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col_idx, value=header)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = _CENTER
        cell.border = _THIN_BORDER


def _write_data_row(ws, row_idx: int, values: list, formats: list[str]) -> None:
    """Write a single data row with formatting."""
    for col_idx, (value, fmt) in enumerate(zip(values, formats), 1):
        cell = ws.cell(row=row_idx, column=col_idx, value=value)
        cell.border = _THIN_BORDER
        cell.alignment = _CENTER
        if fmt:
            cell.number_format = fmt


def _add_nav_bar(ws, wb: Workbook) -> None:
    """Add a navigation bar in row 1 with Home link and Prev/Next sheet links.

    Shifts existing content down by inserting the nav bar at the top.
    Must be called after all sheets are created.
    """
    ws.insert_rows(1)

    # Remove any residual merged ranges that overlap with the new row 1.
    # insert_rows can leave ghost merges that block cell writes.
    stale_merges = [mr for mr in list(ws.merged_cells.ranges) if mr.min_row == 1]
    for mr in stale_merges:
        ws.merged_cells.ranges.discard(mr)

    _NAV_LINK_FONT = Font(size=10, color="4472C4", underline="single", bold=True)
    _NAV_SEP_FONT = Font(size=10, color="999999")

    sheet_names = wb.sheetnames
    current_idx = sheet_names.index(ws.title)

    col = 1
    # Home link
    home_cell = ws.cell(row=1, column=col, value="Home")
    home_cell.hyperlink = "#'Summary'!A1"
    home_cell.font = _NAV_LINK_FONT

    col += 1
    ws.cell(row=1, column=col, value=" | ").font = _NAV_SEP_FONT

    # Previous sheet link
    col += 1
    if current_idx > 1:
        prev_name = sheet_names[current_idx - 1]
        prev_cell = ws.cell(row=1, column=col, value=f"< {prev_name}")
        prev_cell.hyperlink = f"#'{prev_name}'!A1"
        prev_cell.font = _NAV_LINK_FONT
    else:
        ws.cell(row=1, column=col, value="").font = _NAV_SEP_FONT

    col += 1
    ws.cell(row=1, column=col, value=" | ").font = _NAV_SEP_FONT

    # Next sheet link
    col += 1
    if current_idx < len(sheet_names) - 1:
        next_name = sheet_names[current_idx + 1]
        next_cell = ws.cell(row=1, column=col, value=f"{next_name} >")
        next_cell.hyperlink = f"#'{next_name}'!A1"
        next_cell.font = _NAV_LINK_FONT
    else:
        ws.cell(row=1, column=col, value="").font = _NAV_SEP_FONT

    ws.row_dimensions[1].height = 20


def _auto_fit_columns(wb: Workbook) -> None:
    """Auto-fit column widths across all sheets based on cell content.

    Iterates every cell in every sheet, measures content length,
    and sets each column to the maximum observed width (clamped
    between ``_MIN_COL_WIDTH`` and ``_MAX_COL_WIDTH``).  Sheets
    that only contain images (chart sheets) are skipped.
    """
    for ws in wb.worksheets:
        # Skip image-only sheets (charts) — they use a single wide column
        if ws._images and ws.max_row <= 2:
            continue

        col_max: dict[str, float] = {}
        for row in ws.iter_rows():
            for cell in row:
                if cell.value is None:
                    continue
                col_letter = get_column_letter(cell.column)
                # Estimate visual width: take the longest line in the cell
                text = str(cell.value)
                max_line_len = max(
                    (len(line) for line in text.split("\n")),
                    default=0,
                )
                # Add a small buffer for padding / bold text
                width = max_line_len + 3
                if col_letter not in col_max or width > col_max[col_letter]:
                    col_max[col_letter] = width

        for col_letter, width in col_max.items():
            clamped = max(_MIN_COL_WIDTH, min(width, _MAX_COL_WIDTH))
            ws.column_dimensions[col_letter].width = clamped


def export_report(
    summary: AnalysisSummary,
    kpis: list[PipelineKPI],
    output_dir: str,
    filename_template: str | None = None,
    costs: list[PipelineCost] | None = None,
    currency: str = "USD",
    exchange_rate_info: ExchangeRateResult | None = None,
) -> str:
    """Export analysis results to a formatted Excel workbook.

    Args:
        summary: Report-level metadata.
        kpis: List of computed KPIs.
        output_dir: Directory to write the Excel file to.
        filename_template: Optional filename template with placeholders.
        costs: Optional per-pipeline cost estimates.
        currency: Currency code for cost columns (e.g. "USD", "EUR").
        exchange_rate_info: Optional ECB exchange rate metadata for the disclaimer.

    Returns:
        Full path to the generated Excel file.
    """

    wb = Workbook()

    _build_summary_sheet(wb, summary, kpis, costs, currency)
    _build_risk_matrix_sheet(wb, kpis)
    _build_kpi_sheet(wb, kpis, costs, currency)
    _build_cost_analysis_sheet(
        wb,
        costs,
        currency,
        total_days=summary.total_days,
        exchange_rate_info=exchange_rate_info,
    )
    _build_top_longest_sheet(wb, kpis)
    _build_top_failing_sheet(wb, kpis)
    _build_sla_breaches_sheet(wb, kpis)
    _build_cluster_usage_sheet(wb, kpis)
    _build_charts_sheets(wb, kpis)
    _build_cost_chart_sheet(wb, costs, currency)
    _build_definitions_sheet(wb)

    # Write Summary navigation now that all sheets exist
    _write_summary_navigation(wb)

    # Add navigation bar to all sheets except Summary
    for sheet_name in wb.sheetnames:
        if sheet_name != "Summary":
            _add_nav_bar(wb[sheet_name], wb)

    # Auto-fit column widths so content is visible without manual resizing
    _auto_fit_columns(wb)

    # Generate filename
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if filename_template:
        filename = filename_template.format(
            source_type=summary.source_type.upper(),
            environment=summary.environment,
            timestamp=timestamp,
        )
    else:
        filename = (
            f"{summary.source_type.upper()}_KPI_Report"
            f"_{summary.environment}_{timestamp}.xlsx"
        )

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    full_path = str(out_path / filename)
    wb.save(full_path)
    logger.info("Excel report saved to: {}", full_path)
    return full_path


# ---------- Sheet builders ----------


def _build_summary_sheet(
    wb: Workbook,
    summary: AnalysisSummary,
    kpis: list[PipelineKPI],
    costs: list[PipelineCost] | None = None,
    currency: str = "USD",
) -> None:
    """Build the Summary dashboard with resource info, key metrics, gauge, and navigation."""
    ws = wb.active
    ws.title = "Summary"

    # --- Title ---
    _SOURCE_DISPLAY_NAMES: dict[str, str] = {
        "ADF": "Azure Data Factory",
        "DBR": "Databricks",
    }
    display_name = _SOURCE_DISPLAY_NAMES.get(
        summary.source_type.upper(), summary.source_type.upper()
    )
    ws["A1"] = f"{display_name} Performance Report"
    ws["A1"].font = Font(bold=True, size=18)
    ws.merge_cells("A1:D1")

    # --- Resource info (left column) ---
    _LABEL_FONT = Font(bold=True, size=10, color="4472C4")
    _VALUE_FONT = Font(size=10)

    info_rows = [
        ("Environment", summary.environment),
        ("Resource", summary.resource_name),
        ("Resource Group", summary.resource_group),
        ("Analysis Period", f"{summary.date_start} to {summary.date_end}"),
        ("Total Days", summary.total_days),
    ]
    for i, (label, value) in enumerate(info_rows, 3):
        ws.cell(row=i, column=1, value=label).font = _LABEL_FONT
        ws.cell(row=i, column=2, value=value).font = _VALUE_FONT

    # --- Key metrics section ---
    total_failed = sum(k.sum_failed for k in kpis)
    total_succeeded = sum(k.sum_success for k in kpis)
    total_executions = total_failed + total_succeeded
    overall_fail_rate = total_failed / total_executions if total_executions > 0 else 0.0
    total_sla_breaches = sum(k.sla_breach_count for k in kpis)
    # Clamp: breach count can exceed total when one trigger aggregates many runs
    sla_compliant = max(total_executions - total_sla_breaches, 0)
    overall_sla_pct = (
        sla_compliant / total_executions * 100 if total_executions > 0 else 0.0
    )
    mttr_values = [k.mttr_minutes for k in kpis if k.mttr_minutes is not None]
    avg_mttr = sum(mttr_values) / len(mttr_values) if mttr_values else 0.0
    max_streak = max((k.max_failure_streak for k in kpis), default=0)
    pipelines_with_failures = sum(1 for k in kpis if k.sum_failed > 0)

    metrics_start = 9
    ws.cell(row=metrics_start, column=1, value="Key Metrics").font = Font(
        bold=True, size=14
    )

    _METRIC_FILL = PatternFill(
        start_color="F2F2F2", end_color="F2F2F2", fill_type="solid"
    )

    metrics: list[tuple[str, object, str]] = [
        ("Total Pipelines", summary.total_pipelines, "0"),
        ("Total Executions", total_executions, "#,##0"),
        ("Total Failed", total_failed, "#,##0"),
        ("Total Succeeded", total_succeeded, "#,##0"),
        ("Overall Failure Rate", overall_fail_rate, "0.00%"),
        ("Pipelines with Failures", pipelines_with_failures, "0"),
        ("SLA Compliance", overall_sla_pct / 100, "0.00%"),
        ("Total SLA Breaches", total_sla_breaches, "#,##0"),
        ("Avg MTTR (min)", round(avg_mttr, 2), "0.00"),
        ("Worst Failure Streak", max_streak, "0"),
    ]

    if costs:
        total_est = sum(c.estimated_cost for c in costs)
        total_wasted = sum(c.wasted_cost for c in costs)
        efficiency = (
            (total_est - total_wasted) / total_est * 100 if total_est > 0 else 100.0
        )
        yearly_factor = 365.0 / summary.total_days if summary.total_days > 0 else 0.0
        yearly_est = round(total_est * yearly_factor, 2)
        metrics.extend(
            [
                (
                    f"Period Cost ({currency}) [{summary.total_days}d]",
                    round(total_est, 2),
                    "#,##0.00",
                ),
                (f"Yearly Projected Cost ({currency})", yearly_est, "#,##0.00"),
                (f"Total Wasted Cost ({currency})", round(total_wasted, 2), "#,##0.00"),
                ("Cost Efficiency", efficiency / 100, "0.00%"),
            ]
        )

    for idx, (label, value, fmt) in enumerate(metrics):
        row = metrics_start + 1 + idx
        label_cell = ws.cell(row=row, column=1, value=label)
        label_cell.font = Font(bold=True, size=10)
        label_cell.border = _THIN_BORDER
        label_cell.fill = _METRIC_FILL

        value_cell = ws.cell(row=row, column=2, value=value)
        value_cell.font = Font(size=11)
        value_cell.border = _THIN_BORDER
        value_cell.alignment = _CENTER
        if fmt:
            value_cell.number_format = fmt

    # --- Gauge chart (embedded to the right) ---
    risks = calc_risk_scores(kpis)
    gauge_buf = create_risk_gauge_chart(risks)
    gauge_img = Image(gauge_buf)
    ws.add_image(gauge_img, "D3")

    # Navigation is written later by _write_summary_navigation()
    # after all sheets are created. Reserve the row marker so it knows
    # where to start.
    nav_start = metrics_start + len(metrics) + 2
    ws.cell(row=nav_start, column=1, value="Report Navigation").font = Font(
        bold=True, size=14
    )

    # --- Column widths ---
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 55
    ws.column_dimensions["C"].width = 4
    ws.column_dimensions["D"].width = 14


def _write_summary_navigation(wb: Workbook) -> None:
    """Write the navigation section on the Summary sheet.

    Called after all sheets are created so every sheet is included.
    """
    ws = wb["Summary"]

    # Find the "Report Navigation" marker row
    nav_start: int | None = None
    for row in ws.iter_rows(min_col=1, max_col=1):
        if row[0].value == "Report Navigation":
            nav_start = row[0].row
            break

    if nav_start is None:
        return

    _NAV_FONT = Font(size=11, color="4472C4", underline="single")
    _DESC_FONT = Font(size=10, color="666666")

    # Known descriptions for standard sheets; chart sheets get a generic one.
    _SHEET_DESCRIPTIONS: dict[str, str] = {
        "Risk Matrix": "ISO 31000 risk assessment with 5x5 matrix and register",
        "Pipeline KPIs": "Full KPI table for all pipelines, sorted by fail rate",
        "Cost Analysis": "Estimated cost breakdown per pipeline with wasted spend",
        "Top Longest Running": "Top 15 pipelines by average duration",
        "Top Failing": "Top 10 pipelines by failure count",
        "SLA Breaches": "Pipelines exceeding SLA thresholds",
        "Cluster Usage": "Interactive vs job cluster usage per pipeline",
        "KPI Definitions": "Glossary of all KPI metrics and their interpretation",
    }

    # Every sheet except Summary gets a nav entry
    idx = 0
    for sheet_name in wb.sheetnames:
        if sheet_name == "Summary":
            continue
        row = nav_start + 1 + idx
        link_cell = ws.cell(row=row, column=1, value=sheet_name)
        link_cell.hyperlink = f"#'{sheet_name}'!A1"
        link_cell.font = _NAV_FONT
        link_cell.border = _THIN_BORDER

        description = _SHEET_DESCRIPTIONS.get(sheet_name, "")
        if not description and sheet_name.startswith("Chart - "):
            description = f"Visual chart: {sheet_name.removeprefix('Chart - ')}"
        desc_cell = ws.cell(row=row, column=2, value=description)
        desc_cell.border = _THIN_BORDER
        desc_cell.alignment = _LEFT_WRAP
        desc_cell.font = _DESC_FONT
        idx += 1


def _build_cost_chart_sheet(
    wb: Workbook,
    costs: list[PipelineCost] | None = None,
    currency: str = "USD",
) -> None:
    """Build a dedicated chart sheet for the cost distribution chart.

    Only created when cost data is available.
    """
    if not costs:
        return

    ws = wb.create_sheet("Chart - Cost Distribution")

    cell = ws.cell(row=1, column=1, value=f"Cost Distribution ({currency})")
    cell.font = Font(bold=True, size=14)

    chart_buf = create_cost_distribution_chart(costs, currency)
    img = Image(chart_buf)
    ws.add_image(img, "A3")

    ws.column_dimensions["A"].width = 120


def _build_kpi_sheet(
    wb: Workbook,
    kpis: list[PipelineKPI],
    costs: list[PipelineCost] | None = None,
    currency: str = "USD",
) -> None:
    ws = wb.create_sheet("Pipeline KPIs")

    # Exclude cluster columns when no KPIs have cluster data (ADF reports)
    _CLUSTER_FIELDS = {"cluster_type", "interactive_cluster_pct"}
    has_cluster_data = any(k.cluster_type is not None for k in kpis)
    columns = [
        col for col in _KPI_COLUMNS if has_cluster_data or col[0] not in _CLUSTER_FIELDS
    ]

    headers = [col[1] for col in columns]
    widths = [col[2] for col in columns]
    formats = [col[3] for col in columns]
    fields = [col[0] for col in columns]

    # Append cost columns when cost data is available
    cost_map: dict[str, PipelineCost] = {}
    if costs:
        cost_map = {c.name: c for c in costs}
        headers.extend(
            [
                f"Est. Cost ({currency})",
                f"Wasted Cost ({currency})",
                f"Cost/Exec ({currency})",
            ]
        )
        widths.extend([14, 14, 14])
        formats.extend(["#,##0.00", "#,##0.00", "#,##0.0000"])

    _write_header_row(ws, headers)

    sorted_kpis = sorted(kpis, key=lambda k: k.failed_rate, reverse=True)
    for row_idx, kpi in enumerate(sorted_kpis, 2):
        values: list = [getattr(kpi, f) for f in fields]
        row_formats = list(formats)
        if cost_map:
            pc = cost_map.get(kpi.name)
            if pc:
                values.extend(
                    [pc.estimated_cost, pc.wasted_cost, pc.cost_per_execution]
                )
            else:
                values.extend([None, None, None])
        _write_data_row(ws, row_idx, values, row_formats)

    for col_idx, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    # Conditional formatting: FailedRate (column F)
    data_end = len(kpis) + 1
    if data_end > 1:
        ws.conditional_formatting.add(
            f"F2:F{data_end}",
            ColorScaleRule(
                start_type="num",
                start_value=0,
                start_color="63BE7B",
                mid_type="num",
                mid_value=0.5,
                mid_color="FFEB84",
                end_type="num",
                end_value=1,
                end_color="F8696B",
            ),
        )


def _build_cost_summary_section(
    ws,
    costs: list[PipelineCost],
    sorted_costs: list[PipelineCost],
    currency: str,
    total_days: int,
    yearly_factor: float,
    start_row: int,
) -> None:
    """Write a compact cost summary table with period and yearly projections.

    Rows: Total Spend, Useful Spend, Wasted Spend, Waste Ratio,
    Avg Cost / Pipeline, Most Expensive Pipeline, Most Wasteful Pipeline.
    """
    _SUMMARY_TITLE_FONT = Font(bold=True, size=13)
    _SUMMARY_LABEL_FONT = Font(bold=True, size=10)
    _SUMMARY_VALUE_FONT = Font(size=10)
    _SUMMARY_FILL = PatternFill(
        start_color="EDF2F9", end_color="EDF2F9", fill_type="solid"
    )
    _SUMMARY_NOTE_FONT = Font(size=9, italic=True, color="666666")

    # Title
    title_cell = ws.cell(row=start_row, column=1, value="Cost Summary")
    title_cell.font = _SUMMARY_TITLE_FONT
    ws.merge_cells(
        start_row=start_row,
        start_column=1,
        end_row=start_row,
        end_column=4,
    )

    # Header row
    header_row = start_row + 1
    period_label = f"Period ({total_days}d)" if total_days > 0 else "Period"
    summary_headers = [
        "Metric",
        f"{period_label} ({currency})",
        f"Yearly Est. ({currency})",
        "Notes",
    ]
    _write_header_row(ws, summary_headers, row=header_row)

    # Compute aggregates
    total_period = round(sum(c.estimated_cost for c in costs), 2)
    total_yearly = round(total_period * yearly_factor, 2)
    total_wasted = round(sum(c.wasted_cost for c in costs), 2)
    wasted_yearly = round(total_wasted * yearly_factor, 2)
    useful_period = round(total_period - total_wasted, 2)
    useful_yearly = round(useful_period * yearly_factor, 2)
    wasted_pct = (total_wasted / total_period * 100) if total_period > 0 else 0.0
    n_pipelines = len(costs)
    avg_period = round(total_period / n_pipelines, 2) if n_pipelines > 0 else 0.0
    avg_yearly = round(total_yearly / n_pipelines, 2) if n_pipelines > 0 else 0.0

    most_expensive = sorted_costs[-1] if sorted_costs else None
    # sorted_costs is already sorted by wasted_cost desc
    most_expensive = max(costs, key=lambda c: c.estimated_cost)
    most_wasteful = sorted_costs[0] if sorted_costs else None

    summary_data: list[tuple[str, object, object, str]] = [
        ("Total Spend", total_period, total_yearly, "All pipeline executions"),
        ("Useful Spend", useful_period, useful_yearly, "Successful executions only"),
        ("Wasted Spend", total_wasted, wasted_yearly, "Failed / cancelled executions"),
        (
            "Waste Ratio",
            round(wasted_pct, 1),
            round(wasted_pct, 1),
            "Wasted / Total (%)",
        ),
        (
            "Avg Cost / Pipeline",
            avg_period,
            avg_yearly,
            f"Across {n_pipelines} pipelines",
        ),
        (
            "Most Expensive Pipeline",
            most_expensive.name if most_expensive else "N/A",
            "",
            (
                f"{most_expensive.estimated_cost:,.2f} {currency}"
                if most_expensive
                else ""
            ),
        ),
        (
            "Most Wasteful Pipeline",
            most_wasteful.name if most_wasteful else "N/A",
            "",
            (
                f"{most_wasteful.wasted_cost:,.2f} {currency} wasted"
                if most_wasteful
                else ""
            ),
        ),
    ]

    cost_fmt = "#,##0.00"
    pct_fmt = "0.0"

    for idx, (label, period_val, yearly_val, note) in enumerate(summary_data):
        row = header_row + 1 + idx

        label_cell = ws.cell(row=row, column=1, value=label)
        label_cell.font = _SUMMARY_LABEL_FONT
        label_cell.border = _THIN_BORDER
        label_cell.fill = _SUMMARY_FILL

        period_cell = ws.cell(row=row, column=2, value=period_val)
        period_cell.font = _SUMMARY_VALUE_FONT
        period_cell.border = _THIN_BORDER
        period_cell.alignment = _CENTER
        if isinstance(period_val, (int, float)):
            period_cell.number_format = pct_fmt if label == "Waste Ratio" else cost_fmt

        yearly_cell = ws.cell(row=row, column=3, value=yearly_val)
        yearly_cell.font = _SUMMARY_VALUE_FONT
        yearly_cell.border = _THIN_BORDER
        yearly_cell.alignment = _CENTER
        if isinstance(yearly_val, (int, float)):
            yearly_cell.number_format = pct_fmt if label == "Waste Ratio" else cost_fmt

        note_cell = ws.cell(row=row, column=4, value=note)
        note_cell.font = _SUMMARY_NOTE_FONT
        note_cell.border = _THIN_BORDER
        note_cell.alignment = _LEFT_WRAP


def _build_cost_analysis_sheet(
    wb: Workbook,
    costs: list[PipelineCost] | None = None,
    currency: str = "USD",
    total_days: int = 0,
    exchange_rate_info: ExchangeRateResult | None = None,
) -> None:
    """Build the Cost Analysis sheet with per-pipeline cost breakdown.

    Layout (top to bottom):
    1. Title
    2. Cost Summary table (yearly projections overview)
    3. Per-pipeline detail table (sorted by wasted cost descending)
    4. Total row + period info label
    5. Conversion note + Disclaimer

    Adapts columns to the cost data:
    - ADF pipelines: shows Orchestration Cost and Data Movement Cost.
    - DBR pipelines: shows DBU Cost and VM Cost.
    - Always includes a Yearly Projected Cost column when total_days > 0.

    Only created when cost data is available.
    """
    if not costs:
        return

    ws = wb.create_sheet("Cost Analysis")

    # Detect whether this is DBR data (has vm_cost > 0 or interactive_cost_share)
    has_vm = any(c.vm_cost > 0 for c in costs)
    has_interactive = any(c.interactive_cost_share is not None for c in costs)
    is_dbr = has_vm or has_interactive

    # Yearly projection multiplier
    yearly_factor = 365.0 / total_days if total_days > 0 else 0.0

    sorted_costs = sorted(costs, key=lambda c: c.wasted_cost, reverse=True)

    # --- Title ---
    ws["A1"] = f"Cost Analysis ({currency})"
    ws["A1"].font = Font(bold=True, size=16)
    ws.merge_cells("A1:G1")

    # --- Cost Summary Table (rows 2+) ---
    summary_start = 2
    _build_cost_summary_section(
        ws,
        costs=costs,
        sorted_costs=sorted_costs,
        currency=currency,
        total_days=total_days,
        yearly_factor=yearly_factor,
        start_row=summary_start,
    )
    summary_rows = 9  # title + header + 7 data rows

    # --- Per-pipeline detail table ---
    detail_title_row = summary_start + summary_rows + 1

    ws.cell(row=detail_title_row, column=1, value="Per-Pipeline Breakdown").font = Font(
        bold=True, size=13
    )
    ws.merge_cells(
        start_row=detail_title_row,
        start_column=1,
        end_row=detail_title_row,
        end_column=4,
    )

    if is_dbr:
        headers = [
            "Pipeline",
            f"Period Cost ({currency})",
            f"Yearly Est. ({currency})",
            f"Wasted Cost ({currency})",
            f"Cost / Exec ({currency})",
            f"DBU Cost ({currency})",
            f"VM Cost ({currency})",
        ]
        col_widths = [50, 20, 20, 20, 18, 20, 20]
        fmt = [
            "",
            "#,##0.00",
            "#,##0.00",
            "#,##0.00",
            "#,##0.0000",
            "#,##0.00",
            "#,##0.00",
        ]
    else:
        headers = [
            "Pipeline",
            f"Period Cost ({currency})",
            f"Yearly Est. ({currency})",
            f"Wasted Cost ({currency})",
            f"Cost / Exec ({currency})",
            f"Orchestration ({currency})",
            f"Data Movement ({currency})",
        ]
        col_widths = [50, 20, 20, 20, 18, 22, 22]
        fmt = [
            "",
            "#,##0.00",
            "#,##0.00",
            "#,##0.00",
            "#,##0.0000",
            "#,##0.00",
            "#,##0.00",
        ]

    header_row = detail_title_row + 1
    _write_header_row(ws, headers, row=header_row)

    data_start = header_row + 1
    for row_idx, cost in enumerate(sorted_costs, data_start):
        yearly_est = round(cost.estimated_cost * yearly_factor, 2)
        if is_dbr:
            values = [
                cost.name,
                cost.estimated_cost,
                yearly_est,
                cost.wasted_cost,
                cost.cost_per_execution,
                cost.compute_cost,
                cost.vm_cost,
            ]
        else:
            values = [
                cost.name,
                cost.estimated_cost,
                yearly_est,
                cost.wasted_cost,
                cost.cost_per_execution,
                cost.orchestration_cost,
                cost.compute_cost,
            ]
        _write_data_row(ws, row_idx, values, fmt)

    # --- Total row ---
    total_row = data_start + len(sorted_costs)
    _TOTAL_FONT = Font(bold=True, size=11)
    _TOTAL_FILL = PatternFill(
        start_color="D9E2F3", end_color="D9E2F3", fill_type="solid"
    )
    total_period = round(sum(c.estimated_cost for c in costs), 2)
    total_yearly = round(total_period * yearly_factor, 2)
    total_wasted = round(sum(c.wasted_cost for c in costs), 2)

    total_values: list[object] = ["TOTAL", total_period, total_yearly, total_wasted]
    total_values.extend([""] * (len(headers) - len(total_values)))
    total_formats = list(fmt)

    for col_idx, (val, f) in enumerate(zip(total_values, total_formats), 1):
        cell = ws.cell(row=total_row, column=col_idx, value=val)
        cell.font = _TOTAL_FONT
        cell.fill = _TOTAL_FILL
        cell.border = _THIN_BORDER
        if f:
            cell.number_format = f

    for col_idx, width in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    # Conditional formatting on Wasted Cost column (D)
    data_end = data_start + len(sorted_costs) - 1
    if data_end >= data_start:
        ws.conditional_formatting.add(
            f"D{data_start}:D{data_end}",
            ColorScaleRule(
                start_type="num",
                start_value=0,
                start_color="63BE7B",
                end_type="max",
                end_color="F8696B",
            ),
        )

    # Period info label
    if total_days > 0:
        info_row = total_row + 1
        info_cell = ws.cell(
            row=info_row,
            column=1,
            value=f"Analysis period: {total_days} days. "
            f"Yearly estimate = period cost \u00d7 {yearly_factor:.1f}",
        )
        info_cell.font = Font(size=9, italic=True, color="4472C4")
        ws.merge_cells(
            start_row=info_row,
            start_column=1,
            end_row=info_row,
            end_column=4,
        )

    # Conversion note (only when non-USD currency)
    next_row = total_row + 2
    if currency.upper() != "USD":
        if exchange_rate_info is not None:
            conversion_text = (
                f"Currency conversion: 1 USD = {exchange_rate_info.rate} "
                f"{exchange_rate_info.target_currency} "
                f"(ECB reference rate for {exchange_rate_info.ecb_date}, "
                f"fetched at {exchange_rate_info.fetched_at[:19]} UTC)."
            )
        else:
            conversion_text = "Currency conversion: manual exchange rate from config."
        conversion_cell = ws.cell(row=next_row, column=1, value=conversion_text)
        conversion_cell.font = Font(size=9, italic=True, color="4472C4")
        ws.merge_cells(
            start_row=next_row,
            start_column=1,
            end_row=next_row,
            end_column=5,
        )
        next_row += 1

    # Disclaimer row
    disclaimer_cell = ws.cell(
        row=next_row,
        column=1,
        value=(
            "Estimated based on Azure Retail Prices (pay-as-you-go). "
            "Actual costs may differ due to reserved capacity, enterprise agreements, "
            "or volume discounts. This is not a billing statement."
        ),
    )
    disclaimer_cell.font = Font(size=9, italic=True, color="888888")
    ws.merge_cells(
        start_row=next_row,
        start_column=1,
        end_row=next_row,
        end_column=5,
    )


def _build_top_longest_sheet(wb: Workbook, kpis: list[PipelineKPI]) -> None:
    ws = wb.create_sheet("Top Longest Running")
    sorted_kpis = sorted(kpis, key=lambda k: k.avg_duration_min, reverse=True)[:15]

    headers = ["Pipeline / Trigger", "Avg Duration (min)", "P90 (min)", "P99 (min)"]
    _write_header_row(ws, headers)

    for row_idx, kpi in enumerate(sorted_kpis, 2):
        values = [
            kpi.name,
            kpi.avg_duration_min,
            kpi.p90_duration_min,
            kpi.p99_duration_min,
        ]
        _write_data_row(ws, row_idx, values, ["", "0.00", "0.00", "0.00"])

    ws.column_dimensions["A"].width = 50
    ws.column_dimensions["B"].width = 20
    ws.column_dimensions["C"].width = 12
    ws.column_dimensions["D"].width = 12


def _build_top_failing_sheet(wb: Workbook, kpis: list[PipelineKPI]) -> None:
    ws = wb.create_sheet("Top Failing")
    failing = [k for k in kpis if k.sum_failed > 0]
    sorted_kpis = sorted(failing, key=lambda k: k.sum_failed, reverse=True)[:10]

    headers = [
        "Pipeline / Trigger",
        "Failed",
        "Failed Rate",
        "Max Fail Streak",
        "MTTR (min)",
    ]
    _write_header_row(ws, headers)

    for row_idx, kpi in enumerate(sorted_kpis, 2):
        values = [
            kpi.name,
            kpi.sum_failed,
            kpi.failed_rate,
            kpi.max_failure_streak,
            kpi.mttr_minutes,
        ]
        _write_data_row(ws, row_idx, values, ["", "0", "0.00%", "0", "0.00"])

    ws.column_dimensions["A"].width = 50
    ws.column_dimensions["B"].width = 10
    ws.column_dimensions["C"].width = 12
    ws.column_dimensions["D"].width = 16
    ws.column_dimensions["E"].width = 12


def _build_sla_breaches_sheet(wb: Workbook, kpis: list[PipelineKPI]) -> None:
    ws = wb.create_sheet("SLA Breaches")
    breached = [k for k in kpis if k.sla_breach_count > 0]
    sorted_kpis = sorted(breached, key=lambda k: k.sla_breach_count, reverse=True)

    headers = [
        "Pipeline / Trigger",
        "SLA Breaches",
        "SLA Compliance %",
        "Avg Duration (min)",
    ]
    _write_header_row(ws, headers)

    for row_idx, kpi in enumerate(sorted_kpis, 2):
        values = [
            kpi.name,
            kpi.sla_breach_count,
            kpi.sla_compliance_pct,
            kpi.avg_duration_min,
        ]
        _write_data_row(ws, row_idx, values, ["", "0", "0.00", "0.00"])

    ws.column_dimensions["A"].width = 50
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 18
    ws.column_dimensions["D"].width = 20


def _build_cluster_usage_sheet(wb: Workbook, kpis: list[PipelineKPI]) -> None:
    """Build a Cluster Usage sheet for DBR KPIs with cluster data.

    Sorted by interactive_cluster_pct descending (worst cost offenders first).
    Adds conditional formatting: red for 100% interactive, green for 0%.
    """
    dbr_kpis = [k for k in kpis if k.cluster_type is not None]
    if not dbr_kpis:
        return

    ws = wb.create_sheet("Cluster Usage")
    sorted_kpis = sorted(
        dbr_kpis,
        key=lambda k: k.interactive_cluster_pct or 0,
        reverse=True,
    )

    headers = [
        "Pipeline / Trigger",
        "Cluster Type",
        "Interactive %",
        "Trigger Source",
        "Executions",
    ]
    _write_header_row(ws, headers)

    formats = ["", "", "0.00%", "", "0"]
    for row_idx, kpi in enumerate(sorted_kpis, 2):
        total_exec = kpi.sum_failed + kpi.sum_success
        values = [
            kpi.name,
            kpi.cluster_type,
            (kpi.interactive_cluster_pct or 0) / 100,
            kpi.trigger_source,
            total_exec,
        ]
        _write_data_row(ws, row_idx, values, formats)

    ws.column_dimensions["A"].width = 50
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 14
    ws.column_dimensions["D"].width = 16
    ws.column_dimensions["E"].width = 12

    # Conditional formatting on Interactive % column (C)
    data_end = len(sorted_kpis) + 1
    if data_end > 1:
        ws.conditional_formatting.add(
            f"C2:C{data_end}",
            ColorScaleRule(
                start_type="num",
                start_value=0,
                start_color="63BE7B",
                mid_type="num",
                mid_value=0.5,
                mid_color="FFEB84",
                end_type="num",
                end_value=1,
                end_color="F8696B",
            ),
        )


_RISK_LEVEL_EXPLANATIONS: list[tuple[str, str, str, str]] = [
    (
        "Low",
        "1 - 4",
        "63BE7B",
        "Minimal risk. Pipeline operates reliably with rare failures "
        "and low business impact. No immediate action required.",
    ),
    (
        "Medium",
        "5 - 9",
        "FFEB84",
        "Moderate risk. Occasional failures or moderate impact when "
        "they occur. Monitor trends and plan preventive improvements.",
    ),
    (
        "High",
        "10 - 15",
        "FFC000",
        "Significant risk. Frequent failures, slow recovery, or high "
        "business impact. Prioritize investigation and remediation.",
    ),
    (
        "Critical",
        "16 - 25",
        "F8696B",
        "Severe risk. Pipeline is highly unreliable with major business "
        "consequences. Requires immediate attention and escalation.",
    ),
]


def _build_risk_matrix_sheet(wb: Workbook, kpis: list[PipelineKPI]) -> None:
    """Build an ISO 31000 risk matrix with gauge, 5x5 grid, legend, and register.

    Layout:
      - Row 1: Title
      - Row 2: Axis label
      - Rows 3-8: 5x5 grid
      - Below grid: gauge chart image (right side, col H)
      - Below grid: risk level explanation table
      - Below explanation: risk register table
    """
    risks = calc_risk_scores(kpis)
    if not risks:
        ws = wb.create_sheet("Risk Matrix")
        ws["A1"] = "ISO 31000 Risk Matrix"
        ws["A1"].font = Font(bold=True, size=16)
        return

    ws = wb.create_sheet("Risk Matrix")

    # --- Title ---
    ws["A1"] = "ISO 31000 Risk Matrix"
    ws["A1"].font = Font(bold=True, size=16)
    ws.merge_cells("A1:F1")

    # --- Axis label ---
    ws.cell(row=2, column=1, value="Likelihood / Impact").font = Font(
        bold=True, size=10, italic=True
    )

    # --- Risk level color fills ---
    _FILL_LOW = PatternFill(start_color="63BE7B", end_color="63BE7B", fill_type="solid")
    _FILL_MEDIUM = PatternFill(
        start_color="FFEB84", end_color="FFEB84", fill_type="solid"
    )
    _FILL_HIGH = PatternFill(
        start_color="FFC000", end_color="FFC000", fill_type="solid"
    )
    _FILL_CRITICAL = PatternFill(
        start_color="F8696B", end_color="F8696B", fill_type="solid"
    )

    _LEVEL_FILLS = {
        "Low": _FILL_LOW,
        "Medium": _FILL_MEDIUM,
        "High": _FILL_HIGH,
        "Critical": _FILL_CRITICAL,
    }

    def _risk_level_for_cell(likelihood: int, impact: int) -> str:
        score = likelihood * impact
        if score <= 4:
            return "Low"
        if score <= 9:
            return "Medium"
        if score <= 15:
            return "High"
        return "Critical"

    # --- Column headers (Impact 1-5) in row 3, columns B-F ---
    impact_labels = [
        "1 - Negligible",
        "2 - Minor",
        "3 - Moderate",
        "4 - Major",
        "5 - Severe",
    ]
    for col_idx, label in enumerate(impact_labels, 2):
        cell = ws.cell(row=3, column=col_idx, value=label)
        cell.font = Font(bold=True, size=10)
        cell.alignment = _CENTER
        cell.border = _THIN_BORDER

    # --- Row labels (Likelihood 5 down to 1) in rows 4-8, column A ---
    likelihood_labels = [
        "5 - Almost Certain",
        "4 - Likely",
        "3 - Possible",
        "2 - Unlikely",
        "1 - Rare",
    ]
    for row_offset, label in enumerate(likelihood_labels):
        cell = ws.cell(row=4 + row_offset, column=1, value=label)
        cell.font = Font(bold=True, size=10)
        cell.alignment = Alignment(horizontal="left", vertical="top")
        cell.border = _THIN_BORDER

    # --- Build lookup: (likelihood, impact) -> list of pipeline names ---
    grid_map: dict[tuple[int, int], list[str]] = {}
    for r in risks:
        key = (r.likelihood, r.impact)
        grid_map.setdefault(key, []).append(r.name)

    # --- Fill the 5x5 grid (rows 4-8, columns B-F) ---
    for row_offset in range(5):
        likelihood = 5 - row_offset  # 5 at top, 1 at bottom
        for col_offset in range(5):
            impact = col_offset + 1
            cell = ws.cell(row=4 + row_offset, column=2 + col_offset)

            names = grid_map.get((likelihood, impact), [])
            cell.value = "\n".join(names) if names else ""

            level = _risk_level_for_cell(likelihood, impact)
            cell.fill = _LEVEL_FILLS[level]
            cell.border = _THIN_BORDER
            cell.alignment = Alignment(
                horizontal="center", vertical="top", wrap_text=True
            )

    # --- Column widths for the grid ---
    ws.column_dimensions["A"].width = 22
    for col_letter in ["B", "C", "D", "E", "F"]:
        ws.column_dimensions[col_letter].width = 28
    for row_idx in range(4, 9):
        ws.row_dimensions[row_idx].height = 50

    # --- Risk level explanation table ---
    explanation_start = 10
    ws.cell(row=explanation_start, column=1, value="Risk Level Definitions").font = (
        Font(bold=True, size=12)
    )

    legend_headers = ["Risk Level", "Score Range", "Description"]
    legend_header_row = explanation_start + 1
    _write_header_row(ws, legend_headers, row=legend_header_row)

    for idx, (level, score_range, color_hex, description) in enumerate(
        _RISK_LEVEL_EXPLANATIONS
    ):
        row = legend_header_row + 1 + idx
        level_cell = ws.cell(row=row, column=1, value=level)
        level_cell.border = _THIN_BORDER
        level_cell.alignment = _CENTER
        level_cell.font = Font(bold=True)
        level_cell.fill = PatternFill(
            start_color=color_hex, end_color=color_hex, fill_type="solid"
        )

        range_cell = ws.cell(row=row, column=2, value=score_range)
        range_cell.border = _THIN_BORDER
        range_cell.alignment = _CENTER

        desc_cell = ws.cell(row=row, column=3, value=description)
        desc_cell.border = _THIN_BORDER
        desc_cell.alignment = _LEFT_WRAP

        ws.row_dimensions[row].height = 40

    # Widen column C to accommodate descriptions
    ws.column_dimensions["C"].width = max(28, 55)

    # --- Risk register table ---
    register_start = legend_header_row + len(_RISK_LEVEL_EXPLANATIONS) + 2
    ws.cell(row=register_start, column=1, value="Risk Register").font = Font(
        bold=True, size=12
    )

    register_header_row = register_start + 1
    headers = ["Pipeline", "Likelihood", "Impact", "Risk Score", "Risk Level"]
    _write_header_row(ws, headers, row=register_header_row)

    sorted_risks = sorted(risks, key=lambda r: r.risk_score, reverse=True)
    for idx, risk in enumerate(sorted_risks):
        row = register_header_row + 1 + idx
        values = [
            risk.name,
            risk.likelihood,
            risk.impact,
            risk.risk_score,
            risk.risk_level,
        ]
        for col_idx, val in enumerate(values, 1):
            cell = ws.cell(row=row, column=col_idx, value=val)
            cell.border = _THIN_BORDER
            cell.alignment = _CENTER

        # Color the Risk Level cell (column E)
        level_cell = ws.cell(row=row, column=5)
        fill = _LEVEL_FILLS.get(risk.risk_level)
        if fill:
            level_cell.fill = fill


def _build_charts_sheets(wb: Workbook, kpis: list[PipelineKPI]) -> None:
    """Build one dedicated sheet per chart for full-screen readability."""
    charts = generate_all_charts(kpis)

    for title, buf in charts:
        # Sanitize title for sheet name (max 31 chars, no special chars)
        sheet_name = f"Chart - {title}"[:31]
        ws = wb.create_sheet(sheet_name)

        # Title in row 1
        cell = ws.cell(row=1, column=1, value=title)
        cell.font = Font(bold=True, size=14)

        # Embed image starting at row 3 for breathing room
        img = Image(buf)
        ws.add_image(img, "A3")

        ws.column_dimensions["A"].width = 120


def _build_definitions_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("KPI Definitions")

    headers = ["KPI", "Description", "Interpretation"]
    _write_header_row(ws, headers)

    for row_idx, (kpi_name, desc, interp) in enumerate(_KPI_DEFINITIONS, 2):
        cell_a = ws.cell(row=row_idx, column=1, value=kpi_name)
        cell_b = ws.cell(row=row_idx, column=2, value=desc)
        cell_c = ws.cell(row=row_idx, column=3, value=interp)
        for cell in (cell_a, cell_b, cell_c):
            cell.border = _THIN_BORDER
            cell.alignment = _LEFT_WRAP

    ws.column_dimensions["A"].width = 25
    ws.column_dimensions["B"].width = 55
    ws.column_dimensions["C"].width = 40

    for row_idx in range(2, len(_KPI_DEFINITIONS) + 2):
        ws.row_dimensions[row_idx].height = 45
