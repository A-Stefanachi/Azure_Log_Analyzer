"""Tests for Excel report exporter."""

from pathlib import Path

import pytest
from openpyxl import load_workbook

from log_analyzer.classes import (
    AnalysisSummary,
    ExchangeRateResult,
    PipelineCost,
    PipelineKPI,
)
from log_analyzer.excel_exporter import export_report


@pytest.fixture()
def sample_summary() -> AnalysisSummary:
    return AnalysisSummary(
        source_type="adf",
        environment="PRD",
        resource_name="contoso-adf-analytics-001-prd",
        resource_group="RG-CONTOSO-ANALYTICS-PRD",
        date_start="2026-02-01",
        date_end="2026-02-10",
        total_days=10,
        total_pipelines=2,
        total_executions=50,
    )


@pytest.fixture()
def sample_kpis() -> list[PipelineKPI]:
    """ADF-style KPIs (no cluster data)."""
    return [
        PipelineKPI(
            name="PL_A",
            owner="TeamAlpha",
            trigger_source="ADF",
            sum_failed=2,
            sum_success=18,
            failed_rate=0.1,
            avg_duration_min=5.5,
            stddev_duration_min=1.2,
            p50_duration_min=5.0,
            p90_duration_min=7.0,
            p99_duration_min=9.0,
            executions_per_day=2.0,
            max_failure_streak=2,
            mttr_minutes=15.0,
            peak_hour_utc=14,
            sla_breach_count=0,
            sla_compliance_pct=100.0,
        ),
        PipelineKPI(
            name="PL_B",
            owner="DC",
            trigger_source="ADF",
            sum_failed=10,
            sum_success=10,
            failed_rate=0.5,
            avg_duration_min=30.0,
            stddev_duration_min=10.0,
            p50_duration_min=28.0,
            p90_duration_min=45.0,
            p99_duration_min=55.0,
            executions_per_day=1.0,
            max_failure_streak=5,
            mttr_minutes=60.0,
            peak_hour_utc=8,
            sla_breach_count=3,
            sla_compliance_pct=85.0,
        ),
    ]


@pytest.fixture()
def sample_kpis_with_clusters() -> list[PipelineKPI]:
    """DBR-style KPIs with cluster data."""
    return [
        PipelineKPI(
            name="DBR_Job_A",
            trigger_source="ADF",
            sum_failed=2,
            sum_success=18,
            failed_rate=0.1,
            avg_duration_min=5.5,
            p50_duration_min=5.0,
            p90_duration_min=7.0,
            p99_duration_min=9.0,
            executions_per_day=2.0,
            max_failure_streak=1,
            sla_breach_count=0,
            sla_compliance_pct=100.0,
            cluster_type="existing",
            interactive_cluster_pct=100.0,
        ),
        PipelineKPI(
            name="DBR_Job_B",
            trigger_source="Databricks",
            sum_failed=1,
            sum_success=19,
            failed_rate=0.05,
            avg_duration_min=20.0,
            p50_duration_min=18.0,
            p90_duration_min=25.0,
            p99_duration_min=30.0,
            executions_per_day=1.0,
            max_failure_streak=1,
            sla_breach_count=0,
            sla_compliance_pct=100.0,
            cluster_type="new",
            interactive_cluster_pct=0.0,
        ),
    ]


class TestExportReport:
    def test_creates_excel_file(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        assert Path(output_path).exists()
        assert output_path.endswith(".xlsx")

    def test_has_expected_sheets(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        sheet_names = wb.sheetnames
        assert "Summary" in sheet_names
        assert "Risk Matrix" in sheet_names
        assert "Pipeline KPIs" in sheet_names
        assert "Top Longest Running" in sheet_names
        assert "Top Failing" in sheet_names
        assert "SLA Breaches" in sheet_names
        assert "KPI Definitions" in sheet_names
        # 5 individual chart sheets
        chart_sheets = [s for s in sheet_names if s.startswith("Chart - ")]
        assert len(chart_sheets) == 5

    def test_summary_sheet_content(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Summary"]
        # Resource info
        assert "PRD" in str(ws["B3"].value)
        # Key Metrics section has pipeline count
        col_a_values = [
            ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)
        ]
        assert "Total Pipelines" in col_a_values
        assert "Key Metrics" in col_a_values

    def test_summary_has_gauge_image(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Summary"]
        assert len(ws._images) >= 1

    def test_summary_has_navigation_links(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Summary"]
        col_a_values = [
            ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)
        ]
        assert "Report Navigation" in col_a_values
        assert "Risk Matrix" in col_a_values
        assert "Pipeline KPIs" in col_a_values

    def test_kpi_sheet_row_count(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Pipeline KPIs"]
        # Nav bar + Header + 2 data rows
        assert ws.max_row == 4

    def test_sla_breaches_sheet(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["SLA Breaches"]
        # Nav bar + header + 1 data row
        assert ws.max_row == 3

    def test_each_chart_sheet_has_one_image(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        chart_sheets = [s for s in wb.sheetnames if s.startswith("Chart - ")]
        for name in chart_sheets:
            ws = wb[name]
            assert len(ws._images) == 1, f"Sheet '{name}' should have exactly 1 image"

    def test_no_cluster_usage_sheet_for_adf_kpis(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        """ADF KPIs have no cluster data, so Cluster Usage sheet should not appear."""
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        assert "Cluster Usage" not in wb.sheetnames

    def test_cluster_usage_sheet_present_for_dbr(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis_with_clusters: list[PipelineKPI],
    ) -> None:
        output_path = export_report(
            sample_summary, sample_kpis_with_clusters, str(tmp_path)
        )
        wb = load_workbook(output_path)
        assert "Cluster Usage" in wb.sheetnames

    def test_cluster_usage_sheet_row_count(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis_with_clusters: list[PipelineKPI],
    ) -> None:
        output_path = export_report(
            sample_summary, sample_kpis_with_clusters, str(tmp_path)
        )
        wb = load_workbook(output_path)
        ws = wb["Cluster Usage"]
        # Nav bar + header + 2 data rows
        assert ws.max_row == 4

    def test_six_chart_sheets_with_cluster_data(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis_with_clusters: list[PipelineKPI],
    ) -> None:
        """DBR KPIs with cluster data -> 6 chart sheets."""
        output_path = export_report(
            sample_summary, sample_kpis_with_clusters, str(tmp_path)
        )
        wb = load_workbook(output_path)
        chart_sheets = [s for s in wb.sheetnames if s.startswith("Chart - ")]
        assert len(chart_sheets) == 6


# ---------- Cost Analysis tests ----------


@pytest.fixture()
def sample_costs() -> list[PipelineCost]:
    return [
        PipelineCost(
            name="PL_A",
            estimated_cost=50.0,
            wasted_cost=5.0,
            cost_per_execution=2.5,
            compute_cost=40.0,
            orchestration_cost=10.0,
        ),
        PipelineCost(
            name="PL_B",
            estimated_cost=200.0,
            wasted_cost=100.0,
            cost_per_execution=10.0,
            compute_cost=180.0,
            orchestration_cost=20.0,
        ),
    ]


class TestCostAnalysis:
    def test_cost_analysis_sheet_present_with_costs(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        assert "Cost Analysis" in wb.sheetnames

    def test_cost_analysis_sheet_absent_without_costs(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        assert "Cost Analysis" not in wb.sheetnames

    def test_cost_analysis_sorted_by_wasted(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        """Pipeline rows should be sorted by wasted cost descending."""
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        ws = wb["Cost Analysis"]
        # Find pipeline names in column A (skip headers/labels)
        pipeline_names = [
            ws.cell(row=r, column=1).value
            for r in range(1, ws.max_row + 1)
            if ws.cell(row=r, column=1).value in {"PL_A", "PL_B"}
        ]
        assert pipeline_names == ["PL_B", "PL_A"]

    def test_cost_analysis_has_disclaimer(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        ws = wb["Cost Analysis"]
        all_values = [ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)]
        disclaimer_found = any(
            v and "not a billing statement" in str(v).lower() for v in all_values
        )
        assert disclaimer_found

    def test_summary_has_cost_metrics_with_costs(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        ws = wb["Summary"]
        col_a_values = [
            ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)
        ]
        assert any(v and "Period Cost" in str(v) for v in col_a_values)
        assert "Total Wasted Cost (USD)" in col_a_values
        assert "Cost Efficiency" in col_a_values

    def test_summary_no_cost_metrics_without_costs(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Summary"]
        col_a_values = [
            ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)
        ]
        assert all("Total Estimated Cost" not in str(v) for v in col_a_values if v)

    def test_kpi_sheet_has_cost_columns_with_costs(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        ws = wb["Pipeline KPIs"]
        # Row 1 = nav bar, row 2 = headers
        headers = [ws.cell(row=2, column=c).value for c in range(1, ws.max_column + 1)]
        assert "Est. Cost (USD)" in headers
        assert "Wasted Cost (USD)" in headers
        assert "Cost/Exec (USD)" in headers

    def test_kpi_sheet_no_cost_columns_without_costs(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Pipeline KPIs"]
        # Row 1 = nav bar, row 2 = headers
        headers = [ws.cell(row=2, column=c).value for c in range(1, ws.max_column + 1)]
        assert all("Est. Cost" not in str(h) for h in headers if h)

    def test_summary_nav_includes_cost_analysis_with_costs(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        ws = wb["Summary"]
        col_a_values = [
            ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)
        ]
        assert "Cost Analysis" in col_a_values

    def test_cost_analysis_has_currency_in_title(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        output_path = export_report(
            sample_summary,
            sample_kpis,
            str(tmp_path),
            costs=sample_costs,
            currency="EUR",
        )
        wb = load_workbook(output_path)
        ws = wb["Cost Analysis"]
        all_values = [ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)]
        assert any("EUR" in str(v) for v in all_values if v)

    def test_cost_analysis_has_no_inline_chart(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        """Inline chart removed — the chart lives on its own dedicated sheet."""
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        ws = wb["Cost Analysis"]
        assert len(ws._images) == 0

    def test_cost_summary_table_present(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        """Cost Analysis sheet should contain a Cost Summary section."""
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        ws = wb["Cost Analysis"]
        all_values = [ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)]
        assert "Cost Summary" in all_values

    def test_cost_summary_table_has_expected_metrics(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        """Cost Summary table should show key yearly cost metrics."""
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        ws = wb["Cost Analysis"]
        all_values = [ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)]
        assert "Total Spend" in all_values
        assert "Useful Spend" in all_values
        assert "Wasted Spend" in all_values
        assert "Waste Ratio" in all_values
        assert "Avg Cost / Pipeline" in all_values
        assert "Most Expensive Pipeline" in all_values
        assert "Most Wasteful Pipeline" in all_values

    def test_cost_summary_yearly_values_correct(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        """Yearly projections should be period cost * (365 / total_days)."""
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        ws = wb["Cost Analysis"]

        # Find "Total Spend" row
        total_spend_row = None
        for r in range(1, ws.max_row + 1):
            if ws.cell(row=r, column=1).value == "Total Spend":
                total_spend_row = r
                break
        assert total_spend_row is not None

        # Period cost = 50.0 + 200.0 = 250.0
        # Yearly factor = 365 / 10 = 36.5
        # Yearly = 250.0 * 36.5 = 9125.0
        period_val = ws.cell(row=total_spend_row, column=2).value
        yearly_val = ws.cell(row=total_spend_row, column=3).value
        assert period_val == 250.0
        assert yearly_val == 9125.0

    def test_cost_analysis_disclaimer_includes_ecb_rate(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        """When exchange_rate_info is provided, disclaimer includes ECB note."""
        ecb_info = ExchangeRateResult(
            source_currency="USD",
            target_currency="EUR",
            rate=0.9214,
            ecb_date="2026-02-11",
            fetched_at="2026-02-11T14:30:00+00:00",
        )
        output_path = export_report(
            sample_summary,
            sample_kpis,
            str(tmp_path),
            costs=sample_costs,
            currency="EUR",
            exchange_rate_info=ecb_info,
        )
        wb = load_workbook(output_path)
        ws = wb["Cost Analysis"]
        all_values = [
            str(ws.cell(row=r, column=1).value or "") for r in range(1, ws.max_row + 1)
        ]
        ecb_found = any("ECB" in v and "0.9214" in v for v in all_values)
        assert ecb_found, "ECB conversion note not found in Cost Analysis"

    def test_cost_analysis_disclaimer_manual_rate_note(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        """When no ECB info but currency != USD, show manual rate note."""
        output_path = export_report(
            sample_summary,
            sample_kpis,
            str(tmp_path),
            costs=sample_costs,
            currency="EUR",
        )
        wb = load_workbook(output_path)
        ws = wb["Cost Analysis"]
        all_values = [
            str(ws.cell(row=r, column=1).value or "") for r in range(1, ws.max_row + 1)
        ]
        manual_found = any("manual exchange rate" in v.lower() for v in all_values)
        assert manual_found, "Manual rate note not found in Cost Analysis"

    def test_cost_analysis_disclaimer_no_conversion_note_for_usd(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        """When currency is USD, no conversion note should appear."""
        output_path = export_report(
            sample_summary,
            sample_kpis,
            str(tmp_path),
            costs=sample_costs,
            currency="USD",
        )
        wb = load_workbook(output_path)
        ws = wb["Cost Analysis"]
        all_values = [
            str(ws.cell(row=r, column=1).value or "") for r in range(1, ws.max_row + 1)
        ]
        conversion_found = any(
            "conversion" in v.lower() or "ECB" in v for v in all_values
        )
        assert not conversion_found, "Unexpected conversion note for USD"


class TestNavigationBar:
    """Verify every non-Summary sheet has a navigation bar in row 1."""

    def test_non_summary_sheets_have_nav_bar(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        for sheet_name in wb.sheetnames:
            if sheet_name == "Summary":
                continue
            ws = wb[sheet_name]
            row1_values = [
                ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)
            ]
            assert "Home" in row1_values, f"'{sheet_name}' missing Home nav link"

    def test_summary_has_no_nav_bar(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Summary"]
        assert ws.cell(row=1, column=1).value != "Home"

    def test_nav_bar_has_next_link(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        """First non-Summary sheet should have a 'next' link to the following sheet."""
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        sheet_names = wb.sheetnames
        # Second sheet (index 1) is first non-Summary
        first_non_summary = wb[sheet_names[1]]
        # Nav bar spans columns 1-5
        row1_values = [
            str(first_non_summary.cell(row=1, column=c).value or "")
            for c in range(1, 7)
        ]
        next_name = sheet_names[2]
        assert any(next_name in v for v in row1_values)


class TestSummaryNavigationComplete:
    """Verify Summary navigation lists ALL non-Summary sheets including charts."""

    def test_summary_nav_lists_all_sheets(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Summary"]
        col_a_values = [
            ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)
        ]
        for sheet_name in wb.sheetnames:
            if sheet_name == "Summary":
                continue
            assert (
                sheet_name in col_a_values
            ), f"Summary nav missing link to '{sheet_name}'"

    def test_summary_nav_includes_chart_sheets(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Summary"]
        col_a_values = [
            ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)
        ]
        chart_sheets = [s for s in wb.sheetnames if s.startswith("Chart - ")]
        assert len(chart_sheets) >= 5
        for cs in chart_sheets:
            assert cs in col_a_values, f"Summary nav missing chart link '{cs}'"

    def test_summary_nav_has_descriptions(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        """Every nav entry should have a non-empty description in column B."""
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Summary"]
        # Find "Report Navigation" marker
        nav_start = None
        for r in range(1, ws.max_row + 1):
            if ws.cell(row=r, column=1).value == "Report Navigation":
                nav_start = r
                break
        assert nav_start is not None
        # Check every row after the marker has a description in column B
        non_summary_count = len(wb.sheetnames) - 1
        for offset in range(1, non_summary_count + 1):
            row = nav_start + offset
            desc = ws.cell(row=row, column=2).value
            sheet = ws.cell(row=row, column=1).value
            assert desc, f"Nav entry '{sheet}' has no description"


class TestCostDistributionChartSheet:
    """Verify dedicated chart sheet for cost distribution."""

    def test_cost_chart_sheet_present_with_costs(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        assert "Chart - Cost Distribution" in wb.sheetnames

    def test_cost_chart_sheet_absent_without_costs(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
    ) -> None:
        output_path = export_report(sample_summary, sample_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        assert "Chart - Cost Distribution" not in wb.sheetnames

    def test_cost_chart_sheet_has_image(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        output_path = export_report(
            sample_summary, sample_kpis, str(tmp_path), costs=sample_costs
        )
        wb = load_workbook(output_path)
        ws = wb["Chart - Cost Distribution"]
        assert len(ws._images) == 1

    def test_cost_chart_sheet_has_currency_in_title(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        sample_kpis: list[PipelineKPI],
        sample_costs: list[PipelineCost],
    ) -> None:
        output_path = export_report(
            sample_summary,
            sample_kpis,
            str(tmp_path),
            costs=sample_costs,
            currency="EUR",
        )
        wb = load_workbook(output_path)
        ws = wb["Chart - Cost Distribution"]
        all_values = [ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)]
        assert any("EUR" in str(v) for v in all_values if v)
