"""Tests for the cost estimation module."""

import pytest

from log_analyzer.classes import (
    AdfRates,
    CostConfig,
    DbrRates,
    PipelineCost,
    PipelineKPI,
)
from log_analyzer.cost_estimator import estimate_adf_costs, estimate_dbr_costs

# ---------- Helpers ----------


def _make_kpi(**overrides) -> PipelineKPI:
    """Create a PipelineKPI with sensible defaults, allowing overrides."""
    defaults = {
        "name": "test_pipeline",
        "sum_failed": 2,
        "sum_success": 8,
        "failed_rate": 0.2,
        "avg_duration_min": 30.0,
        "p50_duration_min": 25.0,
        "p90_duration_min": 40.0,
        "p99_duration_min": 60.0,
        "executions_per_day": 1.0,
        "max_failure_streak": 1,
    }
    defaults.update(overrides)
    return PipelineKPI(**defaults)


_ADF_RATES = AdfRates(
    orchestration_rate=1.0,
    pipeline_activity_rate=0.005,
    diu_rate=0.25,
    external_activity_rate=0.0,
)

_ADF_RATES_MVNET = AdfRates(
    orchestration_rate=1.50,
    pipeline_activity_rate=1.00,
    diu_rate=0.25,
    external_activity_rate=1.00,
)

_DBR_RATES = DbrRates(
    job_compute_dbu_rate=0.15,
    all_purpose_dbu_rate=0.40,
)

_COST_CONFIG = CostConfig(
    enabled=True,
    adf_default_diu=4,
    adf_activities_per_pipeline=3,
    adf_data_movement_fraction=0.0,
    dbr_avg_dbu_per_hour=4.0,
    dbr_vm_cost_per_dbu_hour=0.35,
    exchange_rate=1.0,
)


# ---------- ADF cost estimation ----------


class TestEstimateAdfCosts:
    def test_returns_one_cost_per_kpi(self) -> None:
        kpis = [_make_kpi(name="PL_A"), _make_kpi(name="PL_B")]
        costs = estimate_adf_costs(kpis, _ADF_RATES, _COST_CONFIG)
        assert len(costs) == 2
        assert all(isinstance(c, PipelineCost) for c in costs)

    def test_names_preserved(self) -> None:
        kpis = [_make_kpi(name="Alpha")]
        costs = estimate_adf_costs(kpis, _ADF_RATES, _COST_CONFIG)
        assert costs[0].name == "Alpha"

    def test_orchestration_cost_formula(self) -> None:
        """orchestration = total_exec * activities * (rate / 1000).
        execution = total_exec * avg_dur_hours * pipeline_activity_rate.
        """
        kpi = _make_kpi(sum_failed=0, sum_success=1000, avg_duration_min=0.0)
        costs = estimate_adf_costs(kpis=[kpi], rates=_ADF_RATES, config=_COST_CONFIG)
        # orchestration = 1000 * 3 * (1.0/1000) = 3.0
        # execution = 1000 * 0.0hr * 0.005 = 0.0
        # data_movement = 0 (fraction = 0.0)
        assert costs[0].orchestration_cost == pytest.approx(3.0)
        assert costs[0].compute_cost == 0.0

    def test_data_movement_cost_formula(self) -> None:
        """data_movement = total_exec * dur_hours * fraction * diu * rate."""
        config = CostConfig(
            enabled=True,
            adf_default_diu=4,
            adf_activities_per_pipeline=3,
            adf_data_movement_fraction=1.0,
        )
        kpi = _make_kpi(sum_failed=0, sum_success=10, avg_duration_min=60.0)
        costs = estimate_adf_costs(kpis=[kpi], rates=_ADF_RATES, config=config)
        # data_movement = 10 * 1.0hr * 1.0 * 4 * 0.25 = 10.0
        assert costs[0].compute_cost == pytest.approx(10.0)

    def test_zero_data_movement_fraction(self) -> None:
        """No Copy Activities → compute_cost (data movement) is zero."""
        kpi = _make_kpi(sum_failed=0, sum_success=10, avg_duration_min=60.0)
        costs = estimate_adf_costs(kpis=[kpi], rates=_ADF_RATES, config=_COST_CONFIG)
        # data_movement_fraction = 0.0 → compute_cost = 0
        assert costs[0].compute_cost == 0.0

    def test_exchange_rate_applied(self) -> None:
        """All costs are multiplied by exchange_rate."""
        config = CostConfig(
            enabled=True,
            adf_default_diu=4,
            adf_activities_per_pipeline=3,
            exchange_rate=0.92,
        )
        kpi = _make_kpi(sum_failed=0, sum_success=1000, avg_duration_min=60.0)
        costs_usd = estimate_adf_costs(
            kpis=[kpi], rates=_ADF_RATES, config=_COST_CONFIG
        )
        costs_eur = estimate_adf_costs(kpis=[kpi], rates=_ADF_RATES, config=config)
        assert costs_eur[0].estimated_cost == pytest.approx(
            costs_usd[0].estimated_cost * 0.92, rel=1e-3
        )

    def test_wasted_cost_proportional_to_failure(self) -> None:
        """wasted = (sum_failed / total) * estimated."""
        kpi = _make_kpi(sum_failed=5, sum_success=5, avg_duration_min=60.0)
        costs = estimate_adf_costs(kpis=[kpi], rates=_ADF_RATES, config=_COST_CONFIG)
        assert costs[0].wasted_cost == pytest.approx(costs[0].estimated_cost * 0.5)

    def test_zero_executions_yields_zero_cost(self) -> None:
        kpi = _make_kpi(sum_failed=0, sum_success=0)
        costs = estimate_adf_costs(kpis=[kpi], rates=_ADF_RATES, config=_COST_CONFIG)
        assert costs[0].estimated_cost == 0.0
        assert costs[0].wasted_cost == 0.0

    def test_all_failed_wasted_equals_estimated(self) -> None:
        kpi = _make_kpi(sum_failed=10, sum_success=0, avg_duration_min=30.0)
        costs = estimate_adf_costs(kpis=[kpi], rates=_ADF_RATES, config=_COST_CONFIG)
        assert costs[0].wasted_cost == pytest.approx(costs[0].estimated_cost)

    def test_empty_kpis_returns_empty(self) -> None:
        costs = estimate_adf_costs([], _ADF_RATES, _COST_CONFIG)
        assert costs == []

    def test_cost_per_execution(self) -> None:
        kpi = _make_kpi(sum_failed=0, sum_success=100, avg_duration_min=30.0)
        costs = estimate_adf_costs(kpis=[kpi], rates=_ADF_RATES, config=_COST_CONFIG)
        assert costs[0].cost_per_execution == pytest.approx(
            costs[0].estimated_cost / 100.0
        )

    def test_external_activity_cost(self) -> None:
        """External activity cost = total_exec * dur_hours * fraction * rate."""
        config = CostConfig(
            enabled=True,
            adf_default_diu=4,
            adf_activities_per_pipeline=3,
            adf_data_movement_fraction=0.0,
            adf_external_activity_fraction=0.5,
            exchange_rate=1.0,
        )
        kpi = _make_kpi(sum_failed=0, sum_success=10, avg_duration_min=60.0)
        costs = estimate_adf_costs(kpis=[kpi], rates=_ADF_RATES_MVNET, config=config)
        # external = 10 * 1.0hr * 0.5 * 1.00 = 5.0
        # orchestration = 10 * 3 * (1.50/1000) = 0.045
        # execution = 10 * 1.0 * 1.00 = 10.0
        # total = (0.045 + 10.0 + 0.0 + 5.0) * 1.0 = 15.045
        assert costs[0].estimated_cost == pytest.approx(15.045)

    def test_inactive_pipeline_cost(self) -> None:
        """Inactive pipeline cost is spread evenly across all pipelines."""
        config = CostConfig(
            enabled=True,
            adf_default_diu=4,
            adf_activities_per_pipeline=3,
            adf_data_movement_fraction=0.0,
            adf_inactive_pipeline_count=10,
            exchange_rate=1.0,
        )
        # 2 active pipelines, 30 days
        kpis = [
            _make_kpi(name="PL_A", sum_failed=0, sum_success=0),
            _make_kpi(name="PL_B", sum_failed=0, sum_success=0),
        ]
        costs = estimate_adf_costs(
            kpis=kpis, rates=_ADF_RATES, config=config, total_days=30
        )
        # inactive total = 10 * 0.80 * (30/30) = 8.0
        # per pipeline = 8.0 / 2 = 4.0
        assert costs[0].estimated_cost == pytest.approx(4.0)
        assert costs[1].estimated_cost == pytest.approx(4.0)

    def test_inactive_pipeline_cost_added_to_active(self) -> None:
        """Inactive cost is added on top of active pipeline costs."""
        config = CostConfig(
            enabled=True,
            adf_default_diu=4,
            adf_activities_per_pipeline=3,
            adf_data_movement_fraction=0.0,
            adf_inactive_pipeline_count=10,
            exchange_rate=1.0,
        )
        kpi = _make_kpi(sum_failed=0, sum_success=1000, avg_duration_min=0.0)
        costs_no_inactive = estimate_adf_costs(
            kpis=[kpi], rates=_ADF_RATES, config=_COST_CONFIG
        )
        costs_with_inactive = estimate_adf_costs(
            kpis=[kpi], rates=_ADF_RATES, config=config, total_days=30
        )
        # inactive per pipeline = 10 * 0.80 * 1.0 / 1 = 8.0
        assert costs_with_inactive[0].estimated_cost == pytest.approx(
            costs_no_inactive[0].estimated_cost + 8.0
        )

    def test_no_inactive_cost_when_zero_days(self) -> None:
        """Inactive pipeline cost is zero when total_days=0."""
        config = CostConfig(
            enabled=True,
            adf_inactive_pipeline_count=10,
            exchange_rate=1.0,
        )
        kpi = _make_kpi(sum_failed=0, sum_success=1000, avg_duration_min=0.0)
        costs = estimate_adf_costs(
            kpis=[kpi], rates=_ADF_RATES, config=config, total_days=0
        )
        costs_baseline = estimate_adf_costs(
            kpis=[kpi], rates=_ADF_RATES, config=_COST_CONFIG
        )
        assert costs[0].estimated_cost == pytest.approx(
            costs_baseline[0].estimated_cost
        )


# ---------- DBR cost estimation ----------


class TestEstimateDbrCosts:
    def test_returns_one_cost_per_kpi(self) -> None:
        kpis = [_make_kpi(name="PL_X"), _make_kpi(name="PL_Y")]
        costs = estimate_dbr_costs(kpis, _DBR_RATES, _COST_CONFIG)
        assert len(costs) == 2

    def test_names_preserved(self) -> None:
        kpis = [_make_kpi(name="Beta")]
        costs = estimate_dbr_costs(kpis, _DBR_RATES, _COST_CONFIG)
        assert costs[0].name == "Beta"

    def test_pure_job_cluster_cost(self) -> None:
        """All runs on job clusters — only job DBU rate applies."""
        kpi = _make_kpi(
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=0.0,
        )
        costs = estimate_dbr_costs(kpis=[kpi], rates=_DBR_RATES, config=_COST_CONFIG)
        # compute_hours = 10 * 1.0 = 10
        # job_dbu_cost = 10 * 4.0 * 0.15 = 6.0
        # vm_cost = 10 * 4.0 * 0.35 = 14.0
        # estimated = (6.0 + 14.0) * 1.0 = 20.0
        assert costs[0].compute_cost == pytest.approx(6.0)
        assert costs[0].vm_cost == pytest.approx(14.0)
        assert costs[0].estimated_cost == pytest.approx(20.0)
        assert (
            costs[0].interactive_cost_share is None
            or costs[0].interactive_cost_share == 0.0
        )

    def test_pure_interactive_cluster_cost(self) -> None:
        """All runs on interactive clusters — only all-purpose DBU rate."""
        kpi = _make_kpi(
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=100.0,
        )
        costs = estimate_dbr_costs(kpis=[kpi], rates=_DBR_RATES, config=_COST_CONFIG)
        # interactive_dbu_cost = 10 * 4.0 * 0.40 = 16.0
        # vm_cost = 10 * 4.0 * 0.35 = 14.0
        # estimated = (16.0 + 14.0) * 1.0 = 30.0
        assert costs[0].compute_cost == pytest.approx(16.0)
        assert costs[0].vm_cost == pytest.approx(14.0)
        assert costs[0].estimated_cost == pytest.approx(30.0)
        assert costs[0].interactive_cost_share == pytest.approx(1.0)

    def test_mixed_cluster_split(self) -> None:
        """50% interactive, 50% job — blended DBU cost."""
        kpi = _make_kpi(
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=50.0,
        )
        costs = estimate_dbr_costs(kpis=[kpi], rates=_DBR_RATES, config=_COST_CONFIG)
        # interactive_hours = 5, job_hours = 5
        # interactive_dbu = 5 * 4.0 * 0.40 = 8.0
        # job_dbu = 5 * 4.0 * 0.15 = 3.0
        # dbu_cost = 11.0
        # vm_cost = 10 * 4.0 * 0.35 = 14.0
        # estimated = (11.0 + 14.0) * 1.0 = 25.0
        assert costs[0].compute_cost == pytest.approx(11.0)
        assert costs[0].vm_cost == pytest.approx(14.0)
        assert costs[0].estimated_cost == pytest.approx(25.0)
        assert costs[0].interactive_cost_share == pytest.approx(8.0 / 11.0, abs=1e-3)

    def test_wasted_cost_proportional(self) -> None:
        kpi = _make_kpi(
            sum_failed=3,
            sum_success=7,
            avg_duration_min=60.0,
            interactive_cluster_pct=0.0,
        )
        costs = estimate_dbr_costs(kpis=[kpi], rates=_DBR_RATES, config=_COST_CONFIG)
        assert costs[0].wasted_cost == pytest.approx(costs[0].estimated_cost * 0.3)

    def test_dbu_override_per_pipeline(self) -> None:
        """Per-pipeline DBU override takes precedence."""
        config = CostConfig(
            enabled=True,
            dbr_avg_dbu_per_hour=2.0,
            dbr_dbu_overrides={"ETL_Main": 5.0},
        )
        kpi = _make_kpi(
            name="ETL_Main",
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=0.0,
        )
        costs = estimate_dbr_costs(kpis=[kpi], rates=_DBR_RATES, config=config)
        # job_dbu_cost = 10 * 5.0 * 0.15 = 7.5
        assert costs[0].compute_cost == pytest.approx(7.5)

    def test_vm_cost_included(self) -> None:
        """VM infrastructure cost is included alongside DBU cost."""
        kpi = _make_kpi(
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=0.0,
        )
        costs = estimate_dbr_costs(kpis=[kpi], rates=_DBR_RATES, config=_COST_CONFIG)
        # vm_cost = 10 * 4.0 * 0.35 = 14.0
        assert costs[0].vm_cost == pytest.approx(14.0)
        # estimated includes both dbu + vm
        assert costs[0].estimated_cost > costs[0].compute_cost

    def test_exchange_rate_applied(self) -> None:
        """All costs multiplied by exchange_rate."""
        config = CostConfig(
            enabled=True,
            dbr_avg_dbu_per_hour=4.0,
            dbr_vm_cost_per_dbu_hour=0.35,
            exchange_rate=0.92,
        )
        kpi = _make_kpi(
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=0.0,
        )
        costs_usd = estimate_dbr_costs(
            kpis=[kpi], rates=_DBR_RATES, config=_COST_CONFIG
        )
        costs_eur = estimate_dbr_costs(kpis=[kpi], rates=_DBR_RATES, config=config)
        assert costs_eur[0].estimated_cost == pytest.approx(
            costs_usd[0].estimated_cost * 0.92, rel=1e-3
        )

    def test_zero_executions_yields_zero(self) -> None:
        kpi = _make_kpi(sum_failed=0, sum_success=0)
        costs = estimate_dbr_costs(kpis=[kpi], rates=_DBR_RATES, config=_COST_CONFIG)
        assert costs[0].estimated_cost == 0.0

    def test_none_interactive_pct_treated_as_zero(self) -> None:
        """When interactive_cluster_pct is None, assume all job cluster."""
        kpi = _make_kpi(
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=None,
        )
        costs = estimate_dbr_costs(kpis=[kpi], rates=_DBR_RATES, config=_COST_CONFIG)
        # All job cluster: dbu = 10 * 4.0 * 0.15 = 6.0
        assert costs[0].compute_cost == pytest.approx(6.0)

    def test_empty_kpis_returns_empty(self) -> None:
        costs = estimate_dbr_costs([], _DBR_RATES, _COST_CONFIG)
        assert costs == []


# ---------- DBR uptime-based interactive model ----------


class TestEstimateDbrCostsUptimeModel:
    """Tests for the uptime-based interactive cluster cost model."""

    _UPTIME_CONFIG = CostConfig(
        enabled=True,
        dbr_avg_dbu_per_hour=4.0,
        dbr_vm_cost_per_dbu_hour=0.25,
        dbr_interactive_daily_uptime_hours=4.0,
        exchange_rate=1.0,
    )

    def test_uptime_model_single_pipeline(self) -> None:
        """Single 100% interactive pipeline gets the full uptime cost."""
        kpi = _make_kpi(
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=100.0,
        )
        costs = estimate_dbr_costs(
            kpis=[kpi],
            rates=_DBR_RATES,
            config=self._UPTIME_CONFIG,
            total_days=365,
        )
        # total_uptime = 4 * 365 = 1460 hours
        # total cost = 1460 * 4.0 * (0.40 + 0.25) = 3796.0
        assert costs[0].estimated_cost == pytest.approx(3796.0, rel=1e-3)

    def test_uptime_model_proportional_split(self) -> None:
        """Two pipelines share interactive uptime cost proportionally."""
        kpi_a = _make_kpi(
            name="A",
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=100.0,
        )
        kpi_b = _make_kpi(
            name="B",
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=100.0,
        )
        costs = estimate_dbr_costs(
            kpis=[kpi_a, kpi_b],
            rates=_DBR_RATES,
            config=self._UPTIME_CONFIG,
            total_days=365,
        )
        # Equal hours → equal cost share
        assert costs[0].estimated_cost == pytest.approx(
            costs[1].estimated_cost, rel=1e-3
        )
        # Combined should equal full uptime cost
        total = costs[0].estimated_cost + costs[1].estimated_cost
        expected = 4 * 365 * 4.0 * (0.40 + 0.25)
        assert total == pytest.approx(expected, rel=1e-3)

    def test_uptime_model_not_used_without_total_days(self) -> None:
        """Uptime model falls back to per-execution when total_days=0."""
        kpi = _make_kpi(
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=100.0,
        )
        costs_uptime = estimate_dbr_costs(
            kpis=[kpi], rates=_DBR_RATES, config=self._UPTIME_CONFIG, total_days=0
        )
        # With total_days=0, uptime model is disabled → same as per-execution
        # (but vm_cost_per_dbu_hour differs, so compare per-execution model only)
        exec_config = CostConfig(
            enabled=True,
            dbr_avg_dbu_per_hour=4.0,
            dbr_vm_cost_per_dbu_hour=0.25,
            exchange_rate=1.0,
        )
        costs_fallback = estimate_dbr_costs(
            kpis=[kpi], rates=_DBR_RATES, config=exec_config
        )
        assert costs_uptime[0].estimated_cost == pytest.approx(
            costs_fallback[0].estimated_cost
        )

    def test_uptime_model_job_clusters_unchanged(self) -> None:
        """Job cluster cost uses per-execution model even with uptime config."""
        kpi = _make_kpi(
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=0.0,
        )
        costs_uptime = estimate_dbr_costs(
            kpis=[kpi],
            rates=_DBR_RATES,
            config=self._UPTIME_CONFIG,
            total_days=365,
        )
        # Pure job: dbu = 10 * 4.0 * 0.15 = 6.0, vm = 10 * 4.0 * 0.25 = 10.0
        assert costs_uptime[0].compute_cost == pytest.approx(6.0)
        assert costs_uptime[0].vm_cost == pytest.approx(10.0)

    def test_uptime_model_exchange_rate_applied(self) -> None:
        """Exchange rate is applied in uptime model."""
        config = CostConfig(
            enabled=True,
            dbr_avg_dbu_per_hour=4.0,
            dbr_vm_cost_per_dbu_hour=0.25,
            dbr_interactive_daily_uptime_hours=4.0,
            exchange_rate=0.92,
        )
        kpi = _make_kpi(
            sum_failed=0,
            sum_success=10,
            avg_duration_min=60.0,
            interactive_cluster_pct=100.0,
        )
        costs_usd = estimate_dbr_costs(
            kpis=[kpi],
            rates=_DBR_RATES,
            config=self._UPTIME_CONFIG,
            total_days=365,
        )
        costs_eur = estimate_dbr_costs(
            kpis=[kpi], rates=_DBR_RATES, config=config, total_days=365
        )
        assert costs_eur[0].estimated_cost == pytest.approx(
            costs_usd[0].estimated_cost * 0.92, rel=1e-3
        )
