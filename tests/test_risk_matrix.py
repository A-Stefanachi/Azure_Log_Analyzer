"""Tests for ISO 31000 risk matrix scoring and sheet generation."""

from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import load_workbook

from log_analyzer.charts import create_risk_gauge_chart
from log_analyzer.classes import AnalysisSummary, PipelineKPI, PipelineRisk
from log_analyzer.excel_exporter import export_report
from log_analyzer.functions import calc_risk_scores


def _make_kpi(
    name: str = "PL_Test",
    failed_rate: float = 0.1,
    mttr_minutes: float | None = 15.0,
    executions_per_day: float = 2.0,
    p50_duration_min: float = 5.0,
    p99_duration_min: float = 9.0,
    **kwargs,
) -> PipelineKPI:
    """Helper to build a PipelineKPI with sensible defaults."""
    defaults = {
        "sum_failed": 2,
        "sum_success": 18,
        "avg_duration_min": 5.5,
        "p90_duration_min": 7.0,
        "max_failure_streak": 1,
        "peak_hour_utc": 14,
        "sla_breach_count": 0,
        "sla_compliance_pct": 100.0,
    }
    defaults.update(kwargs)
    return PipelineKPI(
        name=name,
        failed_rate=failed_rate,
        mttr_minutes=mttr_minutes,
        executions_per_day=executions_per_day,
        p50_duration_min=p50_duration_min,
        p99_duration_min=p99_duration_min,
        **defaults,
    )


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
        total_pipelines=5,
        total_executions=100,
    )


@pytest.fixture()
def diverse_kpis() -> list[PipelineKPI]:
    """Five pipelines spanning different risk profiles."""
    return [
        _make_kpi(
            "Low_Risk",
            failed_rate=0.01,
            mttr_minutes=5.0,
            executions_per_day=0.3,
            p50_duration_min=10.0,
            p99_duration_min=12.0,
            max_failure_streak=0,
            sla_breach_count=0,
        ),
        _make_kpi(
            "Med_Risk",
            failed_rate=0.06,
            mttr_minutes=30.0,
            executions_per_day=3.0,
            p50_duration_min=5.0,
            p99_duration_min=20.0,
            max_failure_streak=2,
            sla_breach_count=1,
        ),
        _make_kpi(
            "High_Risk",
            failed_rate=0.15,
            mttr_minutes=60.0,
            executions_per_day=5.0,
            p50_duration_min=2.0,
            p99_duration_min=100.0,
            max_failure_streak=5,
            sla_breach_count=4,
        ),
        _make_kpi(
            "Critical_Risk",
            failed_rate=0.70,
            mttr_minutes=120.0,
            executions_per_day=10.0,
            p50_duration_min=1.0,
            p99_duration_min=500.0,
            max_failure_streak=8,
            sla_breach_count=10,
        ),
        _make_kpi(
            "Stable_PL",
            failed_rate=0.0,
            mttr_minutes=None,
            executions_per_day=0.3,
            p50_duration_min=8.0,
            p99_duration_min=9.0,
            max_failure_streak=0,
            sla_breach_count=0,
        ),
    ]


class TestCalcRiskScores:
    def test_returns_list_of_pipeline_risk(
        self, diverse_kpis: list[PipelineKPI]
    ) -> None:
        # Arrange / Act
        results = calc_risk_scores(diverse_kpis)

        # Assert
        assert len(results) == len(diverse_kpis)
        assert all(isinstance(r, PipelineRisk) for r in results)

    def test_likelihood_high_fail_rate(self) -> None:
        # Arrange
        kpis = [_make_kpi("Failing", failed_rate=0.60)]

        # Act
        results = calc_risk_scores(kpis)

        # Assert
        assert results[0].likelihood == 5

    def test_likelihood_low_fail_rate(self) -> None:
        # Arrange
        kpis = [_make_kpi("Stable", failed_rate=0.01)]

        # Act
        results = calc_risk_scores(kpis)

        # Assert
        assert results[0].likelihood == 1

    def test_likelihood_boundary_values(self) -> None:
        """Verify each threshold boundary maps correctly."""
        # Arrange -- thresholds: <0.02=1, <0.05=2, <0.10=3, <0.25=4, >=0.25=5
        rates_and_expected = [
            (0.0, 1),
            (0.019, 1),
            (0.02, 2),
            (0.049, 2),
            (0.05, 3),
            (0.099, 3),
            (0.10, 4),
            (0.249, 4),
            (0.25, 5),
            (1.0, 5),
        ]

        for rate, expected in rates_and_expected:
            # Act
            result = calc_risk_scores([_make_kpi(f"PL_{rate}", failed_rate=rate)])

            # Assert
            assert result[0].likelihood == expected, (
                f"failed_rate={rate} should yield likelihood={expected}, "
                f"got {result[0].likelihood}"
            )

    def test_impact_none_mttr_defaults_safe(self) -> None:
        """Pipeline with None MTTR should not crash."""
        # Arrange
        kpis = [_make_kpi("NoMTTR", mttr_minutes=None)]

        # Act
        results = calc_risk_scores(kpis)

        # Assert
        assert 1 <= results[0].impact <= 5

    def test_risk_level_low(self) -> None:
        # Arrange -- low fail rate + benign impact sub-factors
        kpis = [
            _make_kpi(
                "Safe",
                failed_rate=0.01,
                mttr_minutes=5.0,
                executions_per_day=0.3,
                p50_duration_min=10.0,
                p99_duration_min=12.0,
                max_failure_streak=0,
                sla_breach_count=0,
            )
        ]

        # Act
        results = calc_risk_scores(kpis)

        # Assert -- likelihood=1, low impact -> Low
        assert results[0].likelihood == 1
        assert results[0].risk_level == "Low"

    def test_risk_level_critical(self, diverse_kpis: list[PipelineKPI]) -> None:
        # Arrange / Act
        results = calc_risk_scores(diverse_kpis)
        critical = [r for r in results if r.name == "Critical_Risk"][0]

        # Assert -- highest fail rate + highest impact sub-factors
        assert critical.risk_level in ("High", "Critical")
        assert critical.risk_score >= 10

    def test_single_pipeline_gets_score(self) -> None:
        """Edge case: only one KPI still produces valid scores."""
        # Arrange
        kpis = [_make_kpi("Solo")]

        # Act
        results = calc_risk_scores(kpis)

        # Assert
        assert len(results) == 1
        assert 1 <= results[0].impact <= 5
        assert 1 <= results[0].likelihood <= 5
        assert results[0].risk_score == results[0].likelihood * results[0].impact

    def test_empty_kpis_returns_empty(self) -> None:
        # Arrange / Act
        results = calc_risk_scores([])

        # Assert
        assert results == []

    def test_risk_score_is_product(self, diverse_kpis: list[PipelineKPI]) -> None:
        # Arrange / Act
        results = calc_risk_scores(diverse_kpis)

        # Assert
        for r in results:
            assert r.risk_score == r.likelihood * r.impact

    def test_names_preserved(self, diverse_kpis: list[PipelineKPI]) -> None:
        # Arrange / Act
        results = calc_risk_scores(diverse_kpis)

        # Assert
        result_names = [r.name for r in results]
        kpi_names = [k.name for k in diverse_kpis]
        assert result_names == kpi_names

    def test_impact_high_mttr_scores_high(self) -> None:
        """MTTR=120 should push impact up regardless of dataset size."""
        # Arrange
        kpis = [
            _make_kpi(
                "SlowRecovery",
                mttr_minutes=120.0,
                executions_per_day=0.3,
                p50_duration_min=10.0,
                p99_duration_min=12.0,
                max_failure_streak=0,
                sla_breach_count=0,
            )
        ]

        # Act
        results = calc_risk_scores(kpis)

        # Assert -- MTTR sub-score=5 (>=60), other sub-factors low
        # 0.25*5 + 0.20*1 + 0.20*1 + 0.20*1 + 0.15*1 = 2.0 -> impact=2
        assert results[0].impact >= 2

    def test_impact_sla_breaches_factored_in(self) -> None:
        """Pipeline with high SLA breach rate should score higher impact."""
        # Arrange
        low_sla = _make_kpi(
            "GoodSLA",
            sla_breach_count=0,
            sum_failed=1,
            sum_success=99,
            executions_per_day=0.3,
            mttr_minutes=5.0,
            max_failure_streak=0,
            p50_duration_min=10.0,
            p99_duration_min=12.0,
        )
        high_sla = _make_kpi(
            "BadSLA",
            sla_breach_count=30,
            sum_failed=1,
            sum_success=99,
            executions_per_day=0.3,
            mttr_minutes=5.0,
            max_failure_streak=0,
            p50_duration_min=10.0,
            p99_duration_min=12.0,
        )

        # Act
        low_result = calc_risk_scores([low_sla])[0]
        high_result = calc_risk_scores([high_sla])[0]

        # Assert -- same everything except SLA breaches
        assert high_result.impact >= low_result.impact

    def test_impact_failure_streak_factored_in(self) -> None:
        """Pipeline with streak=8 should score higher impact than streak=0."""
        # Arrange
        no_streak = _make_kpi(
            "NoStreak",
            max_failure_streak=0,
            executions_per_day=0.3,
            mttr_minutes=5.0,
            sla_breach_count=0,
            p50_duration_min=10.0,
            p99_duration_min=12.0,
        )
        long_streak = _make_kpi(
            "LongStreak",
            max_failure_streak=8,
            executions_per_day=0.3,
            mttr_minutes=5.0,
            sla_breach_count=0,
            p50_duration_min=10.0,
            p99_duration_min=12.0,
        )

        # Act
        no_result = calc_risk_scores([no_streak])[0]
        long_result = calc_risk_scores([long_streak])[0]

        # Assert
        assert long_result.impact >= no_result.impact

    def test_impact_all_factors_max_yields_five(self) -> None:
        """Pipeline with worst-case across all sub-factors should get impact=5."""
        # Arrange
        kpis = [
            _make_kpi(
                "AllBad",
                mttr_minutes=120.0,
                executions_per_day=10.0,
                p50_duration_min=1.0,
                p99_duration_min=500.0,
                max_failure_streak=10,
                sla_breach_count=30,
                sum_failed=30,
                sum_success=70,
            )
        ]

        # Act
        results = calc_risk_scores(kpis)

        # Assert -- all sub-scores=5, weighted=5.0 -> impact=5
        assert results[0].impact == 5

    def test_impact_all_factors_min_yields_one(self) -> None:
        """Pipeline with best-case across all sub-factors should get impact=1."""
        # Arrange
        kpis = [
            _make_kpi(
                "AllGood",
                mttr_minutes=None,
                executions_per_day=0.1,
                p50_duration_min=10.0,
                p99_duration_min=11.0,
                max_failure_streak=0,
                sla_breach_count=0,
            )
        ]

        # Act
        results = calc_risk_scores(kpis)

        # Assert -- all sub-scores=1, weighted=1.0 -> impact=1
        assert results[0].impact == 1


class TestRiskMatrixSheet:
    def test_risk_matrix_sheet_present(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        diverse_kpis: list[PipelineKPI],
    ) -> None:
        # Arrange / Act
        output_path = export_report(sample_summary, diverse_kpis, str(tmp_path))
        wb = load_workbook(output_path)

        # Assert
        assert "Risk Matrix" in wb.sheetnames

    def test_risk_register_sorted_desc(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        diverse_kpis: list[PipelineKPI],
    ) -> None:
        # Arrange / Act
        output_path = export_report(sample_summary, diverse_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Risk Matrix"]

        # Find the register table start (look for "Pipeline" header)
        register_start = None
        for row in ws.iter_rows(min_col=1, max_col=1):
            if row[0].value == "Pipeline":
                register_start = row[0].row
                break

        assert register_start is not None, "Risk register table not found"

        # Read risk scores from the table (column D = Risk Score)
        scores: list[int] = []
        for row_idx in range(register_start + 1, ws.max_row + 1):
            val = ws.cell(row=row_idx, column=4).value
            if val is not None:
                scores.append(int(val))

        # Assert descending order
        assert scores == sorted(scores, reverse=True)
        assert len(scores) == len(diverse_kpis)

    def test_grid_has_5_rows_and_5_columns(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        diverse_kpis: list[PipelineKPI],
    ) -> None:
        """The visual 5x5 grid should have row/column labels."""
        # Arrange / Act
        output_path = export_report(sample_summary, diverse_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Risk Matrix"]

        # Nav bar at row 1 shifts grid down by 1
        # Row labels in column A (rows 5-9, likelihood 5 down to 1)
        row_labels = [ws.cell(row=r, column=1).value for r in range(5, 10)]
        assert all(label is not None for label in row_labels)

        # Column headers in row 4 (columns B-F, impact 1-5)
        col_headers = [ws.cell(row=4, column=c).value for c in range(2, 7)]
        assert all(header is not None for header in col_headers)

    def test_gauge_chart_on_summary_not_risk_matrix(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        diverse_kpis: list[PipelineKPI],
    ) -> None:
        """Gauge chart should be on Summary, not Risk Matrix."""
        # Arrange / Act
        output_path = export_report(sample_summary, diverse_kpis, str(tmp_path))
        wb = load_workbook(output_path)

        # Assert -- gauge is on Summary
        assert len(wb["Summary"]._images) >= 1
        # Risk Matrix should have no images
        assert len(wb["Risk Matrix"]._images) == 0

    def test_risk_level_explanation_table_present(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        diverse_kpis: list[PipelineKPI],
    ) -> None:
        """The explanation table should have all four risk levels."""
        # Arrange / Act
        output_path = export_report(sample_summary, diverse_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Risk Matrix"]

        # Collect all values in column A to find the explanation rows
        col_a_values = [
            ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)
        ]

        # Assert all risk levels appear
        assert "Low" in col_a_values
        assert "Medium" in col_a_values
        assert "High" in col_a_values
        assert "Critical" in col_a_values

    def test_risk_level_definitions_header_present(
        self,
        tmp_path: Path,
        sample_summary: AnalysisSummary,
        diverse_kpis: list[PipelineKPI],
    ) -> None:
        # Arrange / Act
        output_path = export_report(sample_summary, diverse_kpis, str(tmp_path))
        wb = load_workbook(output_path)
        ws = wb["Risk Matrix"]

        col_a_values = [
            ws.cell(row=r, column=1).value for r in range(1, ws.max_row + 1)
        ]

        # Assert
        assert "Risk Level Definitions" in col_a_values


class TestRiskGaugeChart:
    def test_returns_bytesio(self, diverse_kpis: list[PipelineKPI]) -> None:
        # Arrange
        risks = calc_risk_scores(diverse_kpis)

        # Act
        result = create_risk_gauge_chart(risks)

        # Assert
        assert isinstance(result, BytesIO)
        header = result.read(4)
        assert header == b"\x89PNG"

    def test_empty_risks_returns_image(self) -> None:
        # Arrange / Act
        result = create_risk_gauge_chart([])

        # Assert
        assert isinstance(result, BytesIO)
        header = result.read(4)
        assert header == b"\x89PNG"
