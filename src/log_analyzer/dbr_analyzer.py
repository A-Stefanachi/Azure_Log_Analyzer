"""Databricks job log analyzer."""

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
    is_user_identity,
    parse_resource_id,
    safe_json_parse,
)


class DbrAnalyzer:
    """Analyzer for Databricks job audit logs.

    Args:
        config: Validated SourceConfig for the DBR source.
    """

    def __init__(self, config: SourceConfig) -> None:
        self._config = config
        self._cols = config.columns
        self._action_map = config.action_mapping or {}
        self._trigger_rules = config.trigger_rules or {}
        self._summary_data: dict = {}
        self._parsed: pd.DataFrame = pd.DataFrame()

    def load(self, path: str) -> pd.DataFrame:
        """Load CSV files matching the given path/glob pattern.

        Args:
            path: File path or glob pattern.

        Returns:
            Combined DataFrame.

        Raises:
            FileNotFoundError: If no files match.
        """
        files = glob(path)
        if not files:
            raise FileNotFoundError(f"No files matching pattern: {path}")

        frames = [
            pd.read_csv(f, sep=self._config.source.get("delimiter", ",")) for f in files
        ]
        df = pd.concat(frames, ignore_index=True)
        logger.info("Loaded {} rows from {} DBR file(s)", len(df), len(files))
        return df

    def parse(self, df: pd.DataFrame) -> pd.DataFrame:
        """Parse and enrich the raw Databricks DataFrame.

        Extracts fields from RequestParams JSON, determines trigger sources,
        matches start events to terminal events, computes duration, and
        filters out excluded triggers.

        Args:
            df: Raw DataFrame from load().

        Returns:
            Enriched DataFrame with only completed, non-excluded runs.
        """
        cols = self._cols
        ts_fmt = cols.timestamp_format
        action_col = cols.action_name
        ua_col = cols.user_agent
        rp_col = cols.request_params

        # Parse timestamps
        df[cols.timestamp] = pd.to_datetime(df[cols.timestamp], format=ts_fmt)

        # Extract environment metadata
        sample_rid = str(df[cols.resource_id].iloc[0])
        resource_group = parse_resource_id(sample_rid, "RESOURCEGROUPS")
        workspace = parse_resource_id(sample_rid, "WORKSPACES")
        environment = detect_environment(workspace, self._config.environment_keywords)

        self._summary_data = {
            "resource_group": resource_group,
            "resource_name": workspace,
            "environment": environment,
            "date_start": df[cols.timestamp].min(),
            "date_end": df[cols.timestamp].max(),
        }

        logger.info(
            "DBR context — Workspace: {}, Env: {}, RG: {}",
            workspace,
            environment,
            resource_group,
        )

        # Filter out user identities (keep only service principals)
        id_rules = self._config.identity_rules
        if id_rules and id_rules.exclude_user_emails:
            id_col = id_rules.column
            if id_col in df.columns:
                pre_count = len(df)
                df["_identity_email"] = df[id_col].apply(
                    lambda x: safe_json_parse(x).get(id_rules.email_field, "")
                )
                df["_is_user"] = df["_identity_email"].apply(
                    lambda email: is_user_identity(
                        email,
                        id_rules.user_patterns,
                        id_rules.service_principal_patterns,
                    )
                )
                df = df[~df["_is_user"]].copy()
                df = df.drop(columns=["_identity_email", "_is_user"])
                logger.info(
                    "Identity filter: removed {} user-initiated rows, {} remaining",
                    pre_count - len(df),
                    len(df),
                )

        # Parse RequestParams JSON
        df["_parsed_params"] = df[rp_col].apply(safe_json_parse)
        df["RunId"] = df["_parsed_params"].apply(
            lambda x: x.get("runId") or x.get("jobRunId") or x.get("idInJob", "")
        )
        df["JobId"] = df["_parsed_params"].apply(lambda x: x.get("jobId", ""))
        df["TaskKey"] = df["_parsed_params"].apply(lambda x: x.get("taskKey", ""))
        df["NotebookPath"] = df["_parsed_params"].apply(
            lambda x: x.get("notebookPath", "")
        )
        df["ClusterId"] = df["_parsed_params"].apply(lambda x: x.get("clusterId", ""))
        df["ClusterType"] = df["_parsed_params"].apply(
            lambda x: (
                "Interactive"
                if x.get("jobClusterType", "") == "existing"
                else "Job Cluster"
            )
        )
        df["RunName"] = df["_parsed_params"].apply(lambda x: x.get("run_name", ""))

        # Determine trigger source from UserAgent
        adf_id = str(self._trigger_rules.get("adf_identifier", "AzureDataFactory"))
        exclude_triggers = self._trigger_rules.get("exclude", [])

        def _get_trigger(user_agent: str) -> str:
            if pd.isna(user_agent) or user_agent == "":
                return "Databricks"
            if adf_id in str(user_agent):
                return "ADF"
            if "Mozilla" in str(user_agent):
                return "WebUI"
            return "Databricks"

        df["TriggerSource"] = df[ua_col].apply(_get_trigger)

        # Extract ADF pipeline name from run_name
        adf_prefix = str(self._trigger_rules.get("adf_run_prefix", "ADF_"))

        def _extract_adf_pipeline(run_name: str) -> str:
            if not isinstance(run_name, str) or not run_name.startswith(adf_prefix):
                return ""
            parts = run_name.split("_")
            # Format: ADF_{factory_parts}_{pipeline}_{uuid}
            if len(parts) >= 4:
                # Skip ADF prefix, factory (varies), take middle parts, skip UUID
                return "_".join(parts[2:-1])
            return ""

        df["ADFPipeline"] = df["RunName"].apply(_extract_adf_pipeline)

        # Build trigger info from submitRun events
        submit_action = self._action_map.get("submit", "submitRun")
        submit_events = df[df[action_col] == submit_action]
        run_trigger_info: dict[str, dict] = {}
        for _, row in submit_events.iterrows():
            rid = str(row["RunId"])
            if rid:
                run_trigger_info[rid] = {
                    "TriggerSource": row["TriggerSource"],
                    "ADFPipeline": row["ADFPipeline"],
                    "RunName": row["RunName"],
                }

        # Filter to run lifecycle events
        start_action = self._action_map.get("start", "runStart")
        success_action = self._action_map.get("success", "runSucceeded")
        failed_action = self._action_map.get("failed", "runFailed")

        terminal_actions = [success_action, failed_action]
        run_events = df[df[action_col].isin([start_action] + terminal_actions)].copy()

        start_events = run_events[run_events[action_col] == start_action]
        terminal_events = run_events[
            run_events[action_col].isin(terminal_actions)
        ].copy()

        # Map start times
        start_times = start_events.groupby("RunId")[cols.timestamp].min().to_dict()
        terminal_events["StartTime"] = terminal_events["RunId"].map(start_times)
        terminal_events["EndTime"] = terminal_events[cols.timestamp]
        terminal_events["Duration"] = (
            terminal_events["EndTime"] - terminal_events["StartTime"]
        ).dt.total_seconds() / 60

        # Map status
        terminal_events["Status"] = terminal_events[action_col].map(
            {
                success_action: "Succeeded",
                failed_action: "Failed",
            }
        )

        # Enrich with trigger info from submit events
        def _enrich_trigger(run_id: str, field: str) -> str:
            return run_trigger_info.get(str(run_id), {}).get(field, "")

        terminal_events["TriggerSource"] = terminal_events["RunId"].apply(
            lambda x: _enrich_trigger(x, "TriggerSource") or "Databricks"
        )
        terminal_events["ADFPipeline"] = terminal_events["RunId"].apply(
            lambda x: _enrich_trigger(x, "ADFPipeline")
        )

        # Get notebook paths and cluster info from start events
        nb_map = start_events.groupby("RunId")["NotebookPath"].first().to_dict()
        terminal_events["NotebookPath"] = terminal_events["RunId"].map(nb_map)

        cluster_type_map = (
            start_events.groupby("RunId")["ClusterType"].first().to_dict()
        )
        terminal_events["ClusterType"] = (
            terminal_events["RunId"].map(cluster_type_map).fillna("unknown")
        )

        cluster_id_map = start_events.groupby("RunId")["ClusterId"].first().to_dict()
        terminal_events["ClusterId"] = (
            terminal_events["RunId"].map(cluster_id_map).fillna("")
        )

        # Filter out excluded triggers
        if isinstance(exclude_triggers, list):
            for trigger in exclude_triggers:
                terminal_events = terminal_events[
                    terminal_events["TriggerSource"] != trigger
                ]

        logger.info(
            "Parsed {} terminal DBR runs after filtering",
            len(terminal_events),
        )

        # Build trigger identifier
        def _get_trigger_id(row: pd.Series) -> str:
            if row["TriggerSource"] == "ADF" and row["ADFPipeline"]:
                return row["ADFPipeline"]
            nb = row.get("NotebookPath", "")
            if pd.notna(nb) and nb:
                return f"{row['TriggerSource']}: {str(nb).split('/')[-1]}"
            return f"{row['TriggerSource']}: Job_{row['JobId']}"

        terminal_events["TriggerIdentifier"] = terminal_events.apply(
            _get_trigger_id, axis=1
        )

        # Filter out unnamed jobs (only numeric Job ID, no notebook/pipeline name)
        exclude_unnamed = bool(self._trigger_rules.get("exclude_unnamed_jobs", False))
        if exclude_unnamed:
            pre_count = len(terminal_events)
            has_name = ~terminal_events["TriggerIdentifier"].str.match(
                r"^Databricks: Job_\d+$"
            )
            terminal_events = terminal_events[has_name].copy()
            logger.info(
                "Unnamed job filter: removed {} opaque Job_ID runs, {} remaining",
                pre_count - len(terminal_events),
                len(terminal_events),
            )

        self._parsed = terminal_events
        return terminal_events

    def compute_metrics(self, df: pd.DataFrame) -> list[PipelineKPI]:
        """Compute KPIs grouped by trigger identifier.

        Args:
            df: Parsed DataFrame from parse().

        Returns:
            List of PipelineKPI instances.
        """
        sla_minutes = (
            self._config.sla.default_minutes if self._config.sla else float("inf")
        )
        sla_overrides = self._config.sla.overrides if self._config.sla else {}

        kpis: list[PipelineKPI] = []

        for trigger_id, group in df.groupby("TriggerIdentifier"):
            # Counts
            n_success = int(group[group["Status"] == "Succeeded"]["RunId"].nunique())
            n_failed = int(group[group["Status"] == "Failed"]["RunId"].nunique())

            failed_rate = calc_failed_rate(n_failed, n_success)

            # Duration stats (only where duration is valid)
            valid_dur = group["Duration"].dropna()
            avg_dur = float(valid_dur.mean()) if not valid_dur.empty else 0.0
            std_dur = float(valid_dur.std()) if len(valid_dur) > 1 else None
            p50, p90, p99 = calc_percentiles(valid_dur)

            # Executions per day
            valid_starts = group["StartTime"].dropna()
            if not valid_starts.empty:
                days_active = valid_starts.dt.date.nunique()
            else:
                days_active = 1
            total_runs = n_failed + n_success
            exec_per_day = total_runs / days_active if days_active > 0 else 0.0

            # Failure streak
            ordered_statuses = group.sort_values("EndTime")["Status"].tolist()
            streak = calc_failure_streak(ordered_statuses)

            # MTTR
            mttr_df = group[["EndTime", "Status"]].rename(
                columns={"EndTime": "time", "Status": "status"}
            )
            mttr = calc_mttr(mttr_df, "time", "status")
            if mttr is None:
                mttr = 0.0  # No failures or no recovery observed

            # Peak hour
            valid_starts_hr = group["StartTime"].dropna().dt.hour
            peak_hour = (
                int(valid_starts_hr.mode().iloc[0])
                if not valid_starts_hr.empty
                else None
            )

            # SLA
            pipeline_sla = sla_overrides.get(str(trigger_id), sla_minutes)
            breach_count = int((valid_dur > pipeline_sla).sum())
            sla_pct = (
                ((total_runs - breach_count) / total_runs * 100)
                if total_runs > 0
                else None
            )

            # Trigger source
            trigger_source = group["TriggerSource"].mode().iloc[0]

            # Cluster type
            ct_values = group["ClusterType"].dropna()
            cluster_type = ct_values.mode().iloc[0] if not ct_values.empty else None
            interactive_count = int((ct_values == "Interactive").sum())
            interactive_pct = (
                round(interactive_count / len(ct_values) * 100, 2)
                if len(ct_values) > 0
                else None
            )

            kpis.append(
                PipelineKPI(
                    name=str(trigger_id),
                    trigger_source=trigger_source,
                    sum_failed=n_failed,
                    sum_success=n_success,
                    failed_rate=failed_rate,
                    avg_duration_min=round(avg_dur, 2),
                    stddev_duration_min=(
                        round(std_dur, 2) if std_dur is not None else None
                    ),
                    p50_duration_min=round(p50, 2) if not pd.isna(p50) else 0.0,
                    p90_duration_min=round(p90, 2) if not pd.isna(p90) else 0.0,
                    p99_duration_min=round(p99, 2) if not pd.isna(p99) else 0.0,
                    executions_per_day=round(exec_per_day, 2),
                    max_failure_streak=streak,
                    mttr_minutes=round(mttr, 2) if mttr is not None else None,
                    peak_hour_utc=peak_hour,
                    sla_breach_count=breach_count,
                    sla_compliance_pct=(
                        round(sla_pct, 2) if sla_pct is not None else None
                    ),
                    cluster_type=cluster_type,
                    interactive_cluster_pct=interactive_pct,
                )
            )

        logger.info("Computed KPIs for {} DBR triggers", len(kpis))
        return kpis

    def get_summary(self) -> AnalysisSummary:
        """Return report-level metadata.

        Returns:
            AnalysisSummary with workspace, environment, date range, totals.
        """
        sd = self._summary_data
        date_start = sd["date_start"]
        date_end = sd["date_end"]
        total_days = (date_end - date_start).days + 1

        parsed = self._parsed
        total_pipelines = (
            parsed["TriggerIdentifier"].nunique() if not parsed.empty else 0
        )
        total_executions = parsed["RunId"].nunique() if not parsed.empty else 0

        return AnalysisSummary(
            source_type="dbr",
            environment=sd["environment"],
            resource_name=sd["resource_name"],
            resource_group=sd["resource_group"],
            date_start=str(date_start.date()),
            date_end=str(date_end.date()),
            total_days=total_days,
            total_pipelines=total_pipelines,
            total_executions=total_executions,
        )
