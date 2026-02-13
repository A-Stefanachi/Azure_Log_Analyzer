"""Tests for Databricks analyzer: load, parse, compute_metrics, get_summary."""

import pandas as pd
import pytest

from log_analyzer.classes import AnalysisSummary, PipelineKPI, SourceConfig
from log_analyzer.dbr_analyzer import DbrAnalyzer


class TestDbrAnalyzerLoad:
    def test_load_returns_dataframe(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 14

    def test_load_missing_file_raises(self, dbr_source_config: SourceConfig) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        with pytest.raises(FileNotFoundError):
            analyzer.load("nonexistent/DBR_*.csv")


class TestDbrAnalyzerParse:
    def test_extracts_run_fields(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        assert "RunId" in parsed.columns
        assert "JobId" in parsed.columns
        assert "Duration" in parsed.columns

    def test_filters_webui_triggers(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        # WebUI run (RunId 300) should be excluded
        assert "WebUI" not in parsed["TriggerSource"].values

    def test_identifies_adf_trigger(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        assert "ADF" in parsed["TriggerSource"].values

    def test_computes_duration(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        assert parsed["Duration"].notna().any()

    def test_filters_user_identities(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        """User-initiated run (RunId 400, john.doe@company.com) should be excluded."""
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        run_ids = parsed["RunId"].unique().tolist()
        assert "400" not in run_ids

    def test_filters_unnamed_jobs(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        """Unnamed job (RunId 500, no notebook) should be excluded."""
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        identifiers = parsed["TriggerIdentifier"].unique().tolist()
        # No "Databricks: Job_9876543210" should survive
        unnamed = [t for t in identifiers if t.startswith("Databricks: Job_")]
        assert len(unnamed) == 0

    def test_keeps_service_principal_runs(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        """Runs from service principals (UUID identity) should be kept."""
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        # ADF-triggered run 100 has UUID service principal identity
        run_ids = parsed["RunId"].unique().tolist()
        assert "100" in run_ids

    def test_extracts_cluster_type(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        assert "ClusterType" in parsed.columns
        # Mapped labels: "Interactive" for pre-existing, "Job Cluster" otherwise
        cluster_vals = set(parsed["ClusterType"].unique())
        assert "Interactive" in cluster_vals or "Job Cluster" in cluster_vals

    def test_extracts_cluster_id(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        assert "ClusterId" in parsed.columns
        assert parsed["ClusterId"].notna().any()


class TestDbrAnalyzerMetrics:
    def test_returns_list_of_kpis(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        kpis = analyzer.compute_metrics(parsed)
        assert all(isinstance(k, PipelineKPI) for k in kpis)
        assert len(kpis) >= 1

    def test_trigger_source_populated(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        kpis = analyzer.compute_metrics(parsed)
        for kpi in kpis:
            assert kpi.trigger_source in ("ADF", "Databricks")

    def test_cluster_type_populated(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        kpis = analyzer.compute_metrics(parsed)
        for kpi in kpis:
            assert kpi.cluster_type is not None

    def test_interactive_cluster_pct_populated(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        kpis = analyzer.compute_metrics(parsed)
        for kpi in kpis:
            assert kpi.interactive_cluster_pct is not None
            assert 0 <= kpi.interactive_cluster_pct <= 100

    def test_interactive_pct_correct_for_adf_trigger(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        """ADF-triggered runs use 'existing' clusters, so interactive_pct = 100%."""
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        parsed = analyzer.parse(df)
        kpis = analyzer.compute_metrics(parsed)
        adf_kpis = [k for k in kpis if k.trigger_source == "ADF"]
        for kpi in adf_kpis:
            assert kpi.interactive_cluster_pct == 100.0


class TestDbrAnalyzerSummary:
    def test_returns_summary(
        self, dbr_source_config: SourceConfig, dbr_sample_csv
    ) -> None:
        analyzer = DbrAnalyzer(dbr_source_config)
        df = analyzer.load(dbr_source_config.source["file_pattern"])
        analyzer.parse(df)
        summary = analyzer.get_summary()
        assert isinstance(summary, AnalysisSummary)
        assert summary.source_type == "dbr"
        assert summary.environment == "PRD"
