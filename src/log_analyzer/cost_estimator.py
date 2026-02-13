"""Cost estimation logic for ADF and Databricks pipelines.

Pure calculation module — no I/O or API calls. Takes KPIs + resolved
rates and produces per-pipeline cost breakdowns.
"""

from log_analyzer.classes import (
    AdfRates,
    CostConfig,
    DbrRates,
    PipelineCost,
    PipelineKPI,
)


def estimate_adf_costs(
    kpis: list[PipelineKPI],
    rates: AdfRates,
    config: CostConfig,
    total_days: int = 0,
) -> list[PipelineCost]:
    """Estimate costs for ADF pipelines.

    Cost components (Azure billing model):
        - Orchestration: total_exec * activities_per_pipeline * (orchestration_rate / 1000)
          (rate is per 1,000 activity runs)
        - Execution: total_exec * avg_dur_hours * pipeline_activity_rate
          (rate is per hour of pipeline activity)
        - Data movement: total_exec * avg_dur_hours * data_movement_fraction * diu * diu_rate
          (only for Copy Activity share of pipeline time)
        - External activity: total_exec * avg_dur_hours * external_fraction * external_rate
          (calls to Databricks, Stored Procs, etc.)
        - Inactive pipelines: inactive_count * $0.80 * (total_days / 30)
          (flat charge for pipelines with zero monthly runs, spread evenly)

    All costs are multiplied by exchange_rate for currency conversion.

    Args:
        kpis: List of pipeline KPIs.
        rates: Resolved ADF unit prices.
        config: Cost configuration with DIU and activity assumptions.
        total_days: Number of days in the analysis period.

    Returns:
        List of PipelineCost, one per pipeline.
    """
    results: list[PipelineCost] = []

    # Resolve exchange rate (None = no conversion, treated as 1.0)
    fx_rate = config.exchange_rate if config.exchange_rate is not None else 1.0

    # Inactive pipeline cost: spread evenly across all pipelines
    num_pipelines = len(kpis) or 1
    inactive_total_usd = (
        config.adf_inactive_pipeline_count * 0.80 * (total_days / 30.0)
        if total_days > 0
        else 0.0
    )
    inactive_per_pipeline = inactive_total_usd / num_pipelines * fx_rate

    for kpi in kpis:
        total_exec = kpi.sum_failed + kpi.sum_success
        if total_exec == 0:
            results.append(
                PipelineCost(
                    name=kpi.name,
                    estimated_cost=round(inactive_per_pipeline, 4),
                    wasted_cost=0.0,
                    cost_per_execution=0.0,
                    compute_cost=0.0,
                    orchestration_cost=0.0,
                )
            )
            continue

        avg_dur_hours = kpi.avg_duration_min / 60.0

        # Orchestration: $1.00 per 1K activity runs
        orchestration = (
            total_exec
            * config.adf_activities_per_pipeline
            * (rates.orchestration_rate / 1000.0)
        )

        # Pipeline Activity execution: $0.005 per hour
        execution = total_exec * avg_dur_hours * rates.pipeline_activity_rate

        # Data movement (Copy Activity): $0.25 per DIU-hour,
        # only for the fraction of pipeline time spent on copy activities.
        data_movement = (
            total_exec
            * avg_dur_hours
            * config.adf_data_movement_fraction
            * config.adf_default_diu
            * rates.diu_rate
        )

        # External activity (Databricks, Stored Proc calls)
        external = (
            total_exec
            * avg_dur_hours
            * config.adf_external_activity_fraction
            * rates.external_activity_rate
        )

        estimated = (
            orchestration + execution + data_movement + external
        ) * fx_rate + inactive_per_pipeline
        fail_ratio = kpi.sum_failed / total_exec
        wasted = fail_ratio * estimated
        cost_per_exec = estimated / total_exec

        results.append(
            PipelineCost(
                name=kpi.name,
                estimated_cost=round(estimated, 4),
                wasted_cost=round(wasted, 4),
                cost_per_execution=round(cost_per_exec, 4),
                compute_cost=round(data_movement * fx_rate, 4),
                orchestration_cost=round((orchestration + execution) * fx_rate, 4),
            )
        )

    return results


def estimate_dbr_costs(
    kpis: list[PipelineKPI],
    rates: DbrRates,
    config: CostConfig,
    total_days: int = 0,
) -> list[PipelineCost]:
    """Estimate costs for Databricks pipelines.

    Total price = DBU cost + VM infrastructure cost (as per Azure pricing).

    When ``dbr_interactive_daily_uptime_hours > 0``, interactive cluster
    cost is calculated from cluster **uptime** (hours/day * total_days)
    rather than per-job execution hours — matching real Azure billing
    where the cluster is billed while ON, not just while running jobs.
    The total uptime cost is distributed across pipelines proportionally
    to their share of total interactive execution hours.

    Job clusters always use the per-execution model.

    All costs are multiplied by exchange_rate for currency conversion.

    Args:
        kpis: List of pipeline KPIs.
        rates: Resolved Databricks DBU unit prices.
        config: Cost configuration with DBU assumptions and overrides.
        total_days: Number of days in the analysis period.

    Returns:
        List of PipelineCost, one per pipeline.
    """
    results: list[PipelineCost] = []

    # Resolve exchange rate (None = no conversion, treated as 1.0)
    fx_rate = config.exchange_rate if config.exchange_rate is not None else 1.0

    use_uptime_model = config.dbr_interactive_daily_uptime_hours > 0 and total_days > 0

    # Pre-compute total interactive execution hours for proportional split
    total_interactive_exec_hours = 0.0
    if use_uptime_model:
        for kpi in kpis:
            total_exec = kpi.sum_failed + kpi.sum_success
            if total_exec == 0:
                continue
            avg_dur_hours = kpi.avg_duration_min / 60.0
            compute_hours = total_exec * avg_dur_hours
            interactive_ratio = (kpi.interactive_cluster_pct or 0.0) / 100.0
            total_interactive_exec_hours += compute_hours * interactive_ratio

    for kpi in kpis:
        total_exec = kpi.sum_failed + kpi.sum_success
        if total_exec == 0:
            results.append(
                PipelineCost(
                    name=kpi.name,
                    estimated_cost=0.0,
                    wasted_cost=0.0,
                    cost_per_execution=0.0,
                    compute_cost=0.0,
                )
            )
            continue

        avg_dur_hours = kpi.avg_duration_min / 60.0
        compute_hours = total_exec * avg_dur_hours

        interactive_ratio = (kpi.interactive_cluster_pct or 0.0) / 100.0
        interactive_hours = compute_hours * interactive_ratio
        job_hours = compute_hours - interactive_hours

        dbu_per_hour = config.dbr_dbu_overrides.get(
            kpi.name, config.dbr_avg_dbu_per_hour
        )

        # Job cluster cost — always per-execution
        job_dbu_cost = job_hours * dbu_per_hour * rates.job_compute_dbu_rate

        if use_uptime_model and total_interactive_exec_hours > 0:
            # Uptime-based interactive cluster model
            total_uptime_hours = config.dbr_interactive_daily_uptime_hours * total_days
            total_interactive_cluster_cost = (
                total_uptime_hours
                * dbu_per_hour
                * (rates.all_purpose_dbu_rate + config.dbr_vm_cost_per_dbu_hour)
            )
            pipeline_share = interactive_hours / total_interactive_exec_hours
            pipeline_interactive_cost = pipeline_share * total_interactive_cluster_cost
            interactive_dbu_cost = pipeline_interactive_cost * (
                rates.all_purpose_dbu_rate
                / (rates.all_purpose_dbu_rate + config.dbr_vm_cost_per_dbu_hour)
            )
            interactive_vm_cost = pipeline_interactive_cost - interactive_dbu_cost
        else:
            # Per-execution model (original behaviour)
            interactive_dbu_cost = (
                interactive_hours * dbu_per_hour * rates.all_purpose_dbu_rate
            )
            interactive_vm_cost = (
                interactive_hours * dbu_per_hour * config.dbr_vm_cost_per_dbu_hour
            )

        dbu_cost = interactive_dbu_cost + job_dbu_cost

        # VM cost for job clusters
        job_vm_cost = job_hours * dbu_per_hour * config.dbr_vm_cost_per_dbu_hour
        vm_cost = interactive_vm_cost + job_vm_cost

        estimated = (dbu_cost + vm_cost) * fx_rate
        fail_ratio = kpi.sum_failed / total_exec
        wasted = fail_ratio * estimated
        cost_per_exec = estimated / total_exec

        interactive_share = interactive_dbu_cost / dbu_cost if dbu_cost > 0.0 else None

        results.append(
            PipelineCost(
                name=kpi.name,
                estimated_cost=round(estimated, 4),
                wasted_cost=round(wasted, 4),
                cost_per_execution=round(cost_per_exec, 4),
                compute_cost=round(dbu_cost * fx_rate, 4),
                vm_cost=round(vm_cost * fx_rate, 4),
                interactive_cost_share=(
                    round(interactive_share, 4)
                    if interactive_share is not None
                    else None
                ),
            )
        )

    return results
