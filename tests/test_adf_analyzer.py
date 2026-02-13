"""Tests for ADF analyzer: load, parse, compute_metrics, get_summary."""

import pandas as pd
import pytest

from log_analyzer.adf_analyzer import AdfAnalyzer
from log_analyzer.classes import AnalysisSummary, PipelineKPI, SourceConfig


class TestAdfAnalyzerLoad:
    def test_load_returns_dataframe(
        self, adf_source_config: SourceConfig, adf_sample_csv
    ) -> None:
        analyzer = AdfAnalyzer(adf_source_config)
        df = analyzer.load(adf_source_config.source["file_pattern"])
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 8

    def test_load_missing_file_raises(self, adf_source_config: SourceConfig) -> None:
        analyzer = AdfAnalyzer(adf_source_config)
        with pytest.raises(FileNotFoundError):
            analyzer.load("nonexistent/ADF_*.csv")


class TestAdfAnalyzerParse:
    def test_filters_terminal_statuses(
        self, adf_source_config: SourceConfig, adf_sample_csv
    ) -> None:
        analyzer = AdfAnalyzer(adf_source_config)
        df = analyzer.load(adf_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        # InProgress rows should be removed
        statuses = parsed["Status"].unique().tolist()
        assert "InProgress" not in statuses

    def test_computes_duration(
        self, adf_source_config: SourceConfig, adf_sample_csv
    ) -> None:
        analyzer = AdfAnalyzer(adf_source_config)
        df = analyzer.load(adf_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        assert "Duration" in parsed.columns
        assert parsed["Duration"].notna().all()

    def test_extracts_owner(
        self, adf_source_config: SourceConfig, adf_sample_csv
    ) -> None:
        analyzer = AdfAnalyzer(adf_source_config)
        df = analyzer.load(adf_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        assert "Owner" in parsed.columns
        assert parsed["Owner"].iloc[0] == "TeamAlpha"


class TestAdfAnalyzerMetrics:
    def test_returns_list_of_kpis(
        self, adf_source_config: SourceConfig, adf_sample_csv
    ) -> None:
        analyzer = AdfAnalyzer(adf_source_config)
        df = analyzer.load(adf_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        kpis = analyzer.compute_metrics(parsed)
        assert all(isinstance(k, PipelineKPI) for k in kpis)

    def test_correct_pipeline_count(
        self, adf_source_config: SourceConfig, adf_sample_csv
    ) -> None:
        analyzer = AdfAnalyzer(adf_source_config)
        df = analyzer.load(adf_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        kpis = analyzer.compute_metrics(parsed)
        assert len(kpis) == 2  # PL_A and PL_B

    def test_pl_a_counts(self, adf_source_config: SourceConfig, adf_sample_csv) -> None:
        analyzer = AdfAnalyzer(adf_source_config)
        df = analyzer.load(adf_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        kpis = analyzer.compute_metrics(parsed)
        pl_a = next(k for k in kpis if k.name == "PL_A")
        assert pl_a.sum_success == 3
        assert pl_a.sum_failed == 1
        assert pl_a.failed_rate == pytest.approx(0.25)

    def test_pl_b_failure_streak(
        self, adf_source_config: SourceConfig, adf_sample_csv
    ) -> None:
        analyzer = AdfAnalyzer(adf_source_config)
        df = analyzer.load(adf_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        kpis = analyzer.compute_metrics(parsed)
        pl_b = next(k for k in kpis if k.name == "PL_B")
        assert pl_b.max_failure_streak == 2

    def test_sla_compliance(
        self, adf_source_config: SourceConfig, adf_sample_csv
    ) -> None:
        analyzer = AdfAnalyzer(adf_source_config)
        df = analyzer.load(adf_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        kpis = analyzer.compute_metrics(parsed)
        # All runs are under 60 min SLA
        for kpi in kpis:
            assert kpi.sla_breach_count == 0


class TestAdfAnalyzerSummary:
    def test_returns_summary(
        self, adf_source_config: SourceConfig, adf_sample_csv
    ) -> None:
        analyzer = AdfAnalyzer(adf_source_config)
        df = analyzer.load(adf_source_config.source["file_pattern"])
        analyzer.parse(df)
        summary = analyzer.get_summary()
        assert isinstance(summary, AnalysisSummary)
        assert summary.source_type == "adf"
        assert summary.environment == "PRD"
