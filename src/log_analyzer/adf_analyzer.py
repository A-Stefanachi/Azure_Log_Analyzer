"""ADF (Azure Data Factory) log analyzer."""

from glob import glob

import pandas as pd
from loguru import logger

from log_analyzer.classes import AnalysisSummary, PipelineKPI, SourceConfig
from log_analyzer.functions import (
    calc_failed_rate,
    calc_failure_streak,
    calc_mttr,
    calc_percentiles,
    detect_environment,
    parse_resource_id,
    safe_json_parse,
)


class AdfAnalyzer:
    """Analyzer for Azure Data Factory pipeline run logs.

    Args:
        config: Validated SourceConfig for the ADF source.
    """

    def __init__(self, config: SourceConfig) -> None:
        self._config = config
        self._cols = config.columns
        self._summary_data: dict = {}

    def load(self, path: str) -> pd.DataFrame:
        """Load CSV files matching the given path/glob pattern.

        Args:
            path: File path or glob pattern (e.g. "input/ADF_*.csv").

        Returns:
            Combined DataFrame from all matched CSV files.

        Raises:
            FileNotFoundError: If no files match the pattern.
        """
        files = glob(path)
        if not files:
            raise FileNotFoundError(f"No files matching pattern: {path}")

        frames = [
            pd.read_csv(f, sep=self._config.source.get("delimiter", ",")) for f in files
        ]
        df = pd.concat(frames, ignore_index=True)
        logger.info("Loaded {} rows from {} ADF file(s)", len(df), len(files))
        return df

    def parse(self, df: pd.DataFrame) -> pd.DataFrame:
        """Parse and enrich the raw ADF DataFrame.

        Filters to terminal statuses, computes duration, extracts owner
        and environment metadata.

        Args:
            df: Raw DataFrame from load().

        Returns:
            Enriched DataFrame with only completed runs.
        """
        cols = self._cols
        ts_fmt = cols.timestamp_format

        # Parse timestamps
        df[cols.timestamp] = pd.to_datetime(df[cols.timestamp], format=ts_fmt)

        # Extract environment metadata from first row
        sample_rid = str(df[cols.resource_id].iloc[0])
        resource_group = parse_resource_id(sample_rid, "RESOURCEGROUPS")
        factory_name = parse_resource_id(sample_rid, "FACTORIES")
        environment = detect_environment(
            factory_name, self._config.environment_keywords
        )

        self._summary_data = {
            "resource_group": resource_group,
            "resource_name": factory_name,
            "environment": environment,
            "date_start": df[cols.timestamp].min(),
            "date_end": df[cols.timestamp].max(),
            "total_rows": len(df),
        }

        logger.info(
            "ADF context — Factory: {}, Env: {}, RG: {}",
            factory_name,
            environment,
            resource_group,
        )

        # Filter to terminal statuses only
        success_statuses = self._config.status_mapping.get("success", [])
        failed_statuses = self._config.status_mapping.get("failed", [])
        terminal = success_statuses + failed_statuses
        completed = df[df[cols.status].isin(terminal)].copy()

        # Parse start/end times and compute duration
        completed[cols.start_time] = pd.to_datetime(
            completed[cols.start_time], format=ts_fmt
        )
        completed[cols.end_time] = pd.to_datetime(
            completed[cols.end_time], format=ts_fmt
        )
        completed["Duration"] = (
            completed[cols.end_time] - completed[cols.start_time]
        ).dt.total_seconds() / 60

        # Extract owner from Tags JSON
        if cols.tags and cols.tags in completed.columns:
            completed["Owner"] = completed[cols.tags].apply(
                lambda t: safe_json_parse(t).get("Owner", "Unknown")
            )
        else:
            completed["Owner"] = "Unknown"

        logger.info(
            "Parsed {} terminal runs (filtered from {} total)",
            len(completed),
            len(df),
        )

        self._parsed = completed
        return completed

    def compute_metrics(self, df: pd.DataFrame) -> list[PipelineKPI]:
        """Compute KPIs grouped by pipeline name.

        Args:
            df: Parsed DataFrame from parse().

        Returns:
            List of PipelineKPI instances, one per pipeline.
        """
        cols = self._cols
        pipeline_col = cols.pipeline_name
        status_col = cols.status
        success_statuses = self._config.status_mapping.get("success", [])
        failed_statuses = self._config.status_mapping.get("failed", [])
        sla_minutes = (
            self._config.sla.default_minutes if self._config.sla else float("inf")
        )
        sla_overrides = self._config.sla.overrides if self._config.sla else {}

        kpis: list[PipelineKPI] = []

        for pipeline_name, group in df.groupby(pipeline_col):
            # Counts
            unique_runs = group.drop_duplicates(subset=[cols.run_id])
            n_success = int(
                unique_runs[unique_runs[status_col].isin(success_statuses)][
                    cols.run_id
                ].nunique()
            )
            n_failed = int(
                unique_runs[unique_runs[status_col].isin(failed_statuses)][
                    cols.run_id
                ].nunique()
            )

            # Failed rate
            failed_rate = calc_failed_rate(n_failed, n_success)

            # Duration stats
            durations = group["Duration"]
            avg_dur = float(durations.mean())
            std_dur = float(durations.std()) if len(durations) > 1 else None
            p50, p90, p99 = calc_percentiles(durations)

            # Executions per day
            group_dates = group[cols.start_time].dt.date
            days_active = group_dates.nunique()
            total_runs = n_failed + n_success
            exec_per_day = total_runs / days_active if days_active > 0 else 0.0

            # Failure streak
            ordered_statuses = group.sort_values(cols.start_time)[status_col].tolist()
            streak = calc_failure_streak(ordered_statuses)

            # MTTR
            mttr_df = group[[cols.start_time, status_col]].rename(
                columns={cols.start_time: "time", status_col: "status"}
            )
            mttr = calc_mttr(mttr_df, "time", "status")
            if mttr is None:
                mttr = 0.0  # No failures or no recovery observed

            # Peak hour
            hours = group[cols.start_time].dt.hour
            peak_hour = int(hours.mode().iloc[0]) if not hours.empty else None

            # SLA
            pipeline_sla = sla_overrides.get(str(pipeline_name), sla_minutes)
            breach_count = int((durations > pipeline_sla).sum())
            sla_pct = (
                ((total_runs - breach_count) / total_runs * 100)
                if total_runs > 0
                else None
            )

            # Owner
            owner = group["Owner"].mode().iloc[0] if "Owner" in group.columns else None

            kpis.append(
                PipelineKPI(
                    name=str(pipeline_name),
                    owner=owner,
                    trigger_source="ADF",
                    sum_failed=n_failed,
                    sum_success=n_success,
                    failed_rate=failed_rate,
                    avg_duration_min=round(avg_dur, 2),
                    stddev_duration_min=(
                        round(std_dur, 2) if std_dur is not None else None
                    ),
                    p50_duration_min=round(p50, 2),
                    p90_duration_min=round(p90, 2),
                    p99_duration_min=round(p99, 2),
                    executions_per_day=round(exec_per_day, 2),
                    max_failure_streak=streak,
                    mttr_minutes=round(mttr, 2) if mttr is not None else None,
                    peak_hour_utc=peak_hour,
                    sla_breach_count=breach_count,
                    sla_compliance_pct=(
                        round(sla_pct, 2) if sla_pct is not None else None
                    ),
                )
            )

        logger.info("Computed KPIs for {} ADF pipelines", len(kpis))
        return kpis

    def get_summary(self) -> AnalysisSummary:
        """Return report-level metadata for the analysis.

        Returns:
            AnalysisSummary with environment, date range, totals.
        """
        sd = self._summary_data
        date_start = sd["date_start"]
        date_end = sd["date_end"]
        total_days = (date_end - date_start).days + 1

        parsed = self._parsed
        pipeline_col = self._cols.pipeline_name
        run_id_col = self._cols.run_id

        return AnalysisSummary(
            source_type="adf",
            environment=sd["environment"],
            resource_name=sd["resource_name"],
            resource_group=sd["resource_group"],
            date_start=str(date_start.date()),
            date_end=str(date_end.date()),
            total_days=total_days,
            total_pipelines=parsed[pipeline_col].nunique(),
            total_executions=parsed[run_id_col].nunique(),
        )
