"""Tests for matplotlib chart generation functions."""

from io import BytesIO

import pytest

from log_analyzer.charts import (
    create_cluster_type_chart,
    create_duration_comparison_chart,
    create_failure_rate_chart,
    create_peak_hour_chart,
    create_sla_donut_chart,
    create_volume_chart,
    generate_all_charts,
)
from log_analyzer.classes import PipelineKPI


@pytest.fixture()
def sample_kpis() -> list[PipelineKPI]:
    """Diverse KPI set for chart testing."""
    return [
        PipelineKPI(
            name="PL_Alpha",
            owner="TeamA",
            trigger_source="ADF",
            sum_failed=5,
            sum_success=95,
            failed_rate=0.05,
            avg_duration_min=12.0,
            stddev_duration_min=2.0,
            p50_duration_min=11.0,
            p90_duration_min=15.0,
            p99_duration_min=20.0,
            executions_per_day=3.0,
            max_failure_streak=2,
            mttr_minutes=10.0,
            peak_hour_utc=8,
            sla_breach_count=0,
            sla_compliance_pct=100.0,
        ),
        PipelineKPI(
            name="PL_Beta",
            owner="TeamB",
            trigger_source="ADF",
            sum_failed=30,
            sum_success=70,
            failed_rate=0.30,
            avg_duration_min=45.0,
            stddev_duration_min=15.0,
            p50_duration_min=40.0,
            p90_duration_min=60.0,
            p99_duration_min=80.0,
            executions_per_day=1.5,
            max_failure_streak=8,
            mttr_minutes=120.0,
            peak_hour_utc=14,
            sla_breach_count=10,
            sla_compliance_pct=90.0,
        ),
        PipelineKPI(
            name="PL_Gamma",
            owner="TeamC",
            trigger_source="Databricks",
            sum_failed=50,
            sum_success=50,
            failed_rate=0.50,
            avg_duration_min=90.0,
            stddev_duration_min=30.0,
            p50_duration_min=85.0,
            p90_duration_min=120.0,
            p99_duration_min=150.0,
            executions_per_day=0.5,
            max_failure_streak=15,
            mttr_minutes=None,
            peak_hour_utc=22,
            sla_breach_count=25,
            sla_compliance_pct=75.0,
        ),
    ]


def _assert_valid_png(buf: BytesIO) -> None:
    """Assert the buffer contains a non-empty PNG."""
    buf.seek(0)
    header = buf.read(8)
    assert len(header) > 0, "Buffer is empty"
    # PNG magic bytes
    assert header[:4] == b"\x89PNG", "Not a valid PNG"


@pytest.fixture()
def sample_kpis_with_clusters() -> list[PipelineKPI]:
    """KPI set including cluster data (DBR-like)."""
    return [
        PipelineKPI(
            name="DBR_Job_A",
            trigger_source="ADF",
            sum_failed=5,
            sum_success=45,
            failed_rate=0.10,
            avg_duration_min=10.0,
            p50_duration_min=9.0,
            p90_duration_min=13.0,
            p99_duration_min=18.0,
            executions_per_day=5.0,
            max_failure_streak=1,
            cluster_type="existing",
            interactive_cluster_pct=100.0,
        ),
        PipelineKPI(
            name="DBR_Job_B",
            trigger_source="Databricks",
            sum_failed=2,
            sum_success=48,
            failed_rate=0.04,
            avg_duration_min=20.0,
            p50_duration_min=18.0,
            p90_duration_min=25.0,
            p99_duration_min=30.0,
            executions_per_day=3.0,
            max_failure_streak=1,
            cluster_type="new",
            interactive_cluster_pct=0.0,
        ),
    ]


class TestCreateFailureRateChart:
    def test_returns_bytesio(self, sample_kpis: list[PipelineKPI]) -> None:
        buf = create_failure_rate_chart(sample_kpis)
        assert isinstance(buf, BytesIO)
        _assert_valid_png(buf)

    def test_empty_kpis(self) -> None:
        buf = create_failure_rate_chart([])
        assert isinstance(buf, BytesIO)
        _assert_valid_png(buf)


class TestCreateDurationComparisonChart:
    def test_returns_valid_png(self, sample_kpis: list[PipelineKPI]) -> None:
        buf = create_duration_comparison_chart(sample_kpis)
        _assert_valid_png(buf)

    def test_empty_kpis(self) -> None:
        buf = create_duration_comparison_chart([])
        _assert_valid_png(buf)


class TestCreateSlaDonutChart:
    def test_returns_valid_png(self, sample_kpis: list[PipelineKPI]) -> None:
        buf = create_sla_donut_chart(sample_kpis)
        _assert_valid_png(buf)

    def test_no_breaches(self) -> None:
        kpi = PipelineKPI(
            name="perfect",
            sum_failed=0,
            sum_success=100,
            failed_rate=0.0,
            avg_duration_min=5.0,
            p50_duration_min=5.0,
            p90_duration_min=5.0,
            p99_duration_min=5.0,
            executions_per_day=1.0,
            max_failure_streak=0,
            sla_breach_count=0,
            sla_compliance_pct=100.0,
        )
        buf = create_sla_donut_chart([kpi])
        _assert_valid_png(buf)

    def test_empty_kpis(self) -> None:
        buf = create_sla_donut_chart([])
        _assert_valid_png(buf)


class TestCreatePeakHourChart:
    def test_returns_valid_png(self, sample_kpis: list[PipelineKPI]) -> None:
        buf = create_peak_hour_chart(sample_kpis)
        _assert_valid_png(buf)

    def test_empty_kpis(self) -> None:
        buf = create_peak_hour_chart([])
        _assert_valid_png(buf)


class TestCreateVolumeChart:
    def test_returns_valid_png(self, sample_kpis: list[PipelineKPI]) -> None:
        buf = create_volume_chart(sample_kpis)
        _assert_valid_png(buf)

    def test_empty_kpis(self) -> None:
        buf = create_volume_chart([])
        _assert_valid_png(buf)


class TestCreateClusterTypeChart:
    def test_returns_valid_png(
        self, sample_kpis_with_clusters: list[PipelineKPI]
    ) -> None:
        buf = create_cluster_type_chart(sample_kpis_with_clusters)
        _assert_valid_png(buf)

    def test_no_cluster_data(self) -> None:
        """KPIs without cluster_type should still produce a valid PNG."""
        kpi = PipelineKPI(
            name="no_cluster",
            sum_failed=0,
            sum_success=10,
            failed_rate=0.0,
            avg_duration_min=5.0,
            p50_duration_min=5.0,
            p90_duration_min=5.0,
            p99_duration_min=5.0,
            executions_per_day=1.0,
            max_failure_streak=0,
        )
        buf = create_cluster_type_chart([kpi])
        _assert_valid_png(buf)

    def test_empty_kpis(self) -> None:
        buf = create_cluster_type_chart([])
        _assert_valid_png(buf)


class TestGenerateAllCharts:
    def test_returns_five_charts_without_cluster_data(
        self, sample_kpis: list[PipelineKPI]
    ) -> None:
        """No cluster data -> 5 charts (cluster chart excluded)."""
        charts = generate_all_charts(sample_kpis)
        assert len(charts) == 5

    def test_returns_six_charts_with_cluster_data(
        self, sample_kpis_with_clusters: list[PipelineKPI]
    ) -> None:
        """With cluster data -> 6 charts."""
        charts = generate_all_charts(sample_kpis_with_clusters)
        assert len(charts) == 6

    def test_all_have_title_and_buffer(self, sample_kpis: list[PipelineKPI]) -> None:
        charts = generate_all_charts(sample_kpis)
        for title, buf in charts:
            assert isinstance(title, str)
            assert len(title) > 0
            _assert_valid_png(buf)

    def test_empty_kpis_returns_five(self) -> None:
        charts = generate_all_charts([])
        assert len(charts) == 5
