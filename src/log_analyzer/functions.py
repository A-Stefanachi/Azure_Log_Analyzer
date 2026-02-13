"""Shared utility functions used across analyzers."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime

import pandas as pd

from log_analyzer.classes import PipelineKPI, PipelineRisk


def detect_environment(name: str, keywords: list[str]) -> str:
    """Detect environment from a resource name by matching keywords.

    Args:
        name: Resource name to search (e.g. factory or workspace name).
        keywords: Ordered list of environment keywords to match.

    Returns:
        Matched keyword or "Unknown".
    """
    upper = name.upper()
    for keyword in keywords:
        if keyword in upper:
            return keyword
    return "Unknown"


def parse_resource_id(resource_id: str, key: str) -> str:
    """Extract a segment value from an Azure ResourceId string.

    Args:
        resource_id: Full Azure ResourceId path.
        key: The segment key to find (e.g. "RESOURCEGROUPS", "FACTORIES").

    Returns:
        The value following the key segment, or "Unknown".
    """
    parts = resource_id.split("/")
    for i, part in enumerate(parts):
        if part.upper() == key.upper() and i + 1 < len(parts):
            return parts[i + 1]
    return "Unknown"


def safe_json_parse(raw: str | None) -> dict:
    """Parse a JSON string safely, returning empty dict on failure.

    Args:
        raw: JSON string or None.

    Returns:
        Parsed dict or empty dict.
    """
    if not raw:
        return {}
    try:
        result = json.loads(raw)
        return result if isinstance(result, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def calc_failed_rate(failed: int, success: int) -> float:
    """Calculate failure rate as a ratio.

    Args:
        failed: Count of failed executions.
        success: Count of successful executions.

    Returns:
        Ratio of failed to total, or NaN if total is zero.
    """
    total = failed + success
    if total == 0:
        return float("nan")
    return failed / total


def calc_percentiles(series: pd.Series) -> tuple[float, float, float]:
    """Calculate P50, P90, P99 for a numeric series.

    Args:
        series: Numeric pandas Series.

    Returns:
        Tuple of (p50, p90, p99).
    """
    if series.empty:
        return float("nan"), float("nan"), float("nan")
    p50 = float(series.quantile(0.50))
    p90 = float(series.quantile(0.90))
    p99 = float(series.quantile(0.99))
    return p50, p90, p99


def calc_failure_streak(statuses: list[str]) -> int:
    """Calculate the maximum consecutive failure streak.

    Args:
        statuses: Ordered list of status strings.

    Returns:
        Length of the longest consecutive "Failed" run.
    """
    max_streak = 0
    current = 0
    for status in statuses:
        if status == "Failed":
            current += 1
            max_streak = max(max_streak, current)
        else:
            current = 0
    return max_streak


def calc_mttr(events: pd.DataFrame, time_col: str, status_col: str) -> float | None:
    """Calculate Mean Time To Recovery in minutes.

    Measures the time from the first failure in a failure sequence
    to the next success.

    Args:
        events: DataFrame sorted by time with status and timestamp columns.
        time_col: Name of the timestamp column.
        status_col: Name of the status column.

    Returns:
        Average recovery time in minutes, or None if no recovery observed.
    """
    sorted_events = events.sort_values(time_col).reset_index(drop=True)
    recovery_times: list[float] = []
    first_failure_time = None

    for _, row in sorted_events.iterrows():
        if row[status_col] == "Failed" and first_failure_time is None:
            first_failure_time = row[time_col]
        elif row[status_col] == "Succeeded" and first_failure_time is not None:
            delta = (row[time_col] - first_failure_time).total_seconds() / 60
            recovery_times.append(delta)
            first_failure_time = None

    if not recovery_times:
        return None
    return sum(recovery_times) / len(recovery_times)


def is_user_identity(
    email: str,
    user_patterns: list[str],
    service_principal_patterns: list[str],
) -> bool:
    """Classify whether an identity email belongs to a human user.

    Service principal patterns take precedence: if the email matches
    any SP pattern, it is NOT a user regardless of user patterns.

    Args:
        email: The email/identity string to classify.
        user_patterns: Regex patterns that match human user emails.
        service_principal_patterns: Regex patterns that match service principals.

    Returns:
        True if the identity is a human user, False otherwise.
    """
    if not email:
        return False

    # Service principal patterns take precedence (always keep)
    for pattern in service_principal_patterns:
        if re.search(pattern, email):
            return False

    # Check user patterns
    for pattern in user_patterns:
        if re.search(pattern, email):
            return True

    return False


def classify_business_hours(
    timestamp: datetime, start: int, end: int, weekdays_only: bool = True
) -> bool:
    """Check if a timestamp falls within business hours.

    Args:
        timestamp: The datetime to classify.
        start: Business hours start (UTC hour, inclusive).
        end: Business hours end (UTC hour, exclusive).
        weekdays_only: If True, weekends are always off-hours.

    Returns:
        True if within business hours, False otherwise.
    """
    if weekdays_only and timestamp.weekday() >= 5:
        return False
    return start <= timestamp.hour < end


# ---------- ISO 31000 Risk Scoring ----------

_LIKELIHOOD_THRESHOLDS: list[tuple[float, int]] = [
    (0.02, 1),
    (0.05, 2),
    (0.10, 3),
    (0.25, 4),
]

_RISK_LEVEL_BANDS: list[tuple[int, str]] = [
    (4, "Low"),
    (9, "Medium"),
    (15, "High"),
    (25, "Critical"),
]

# Absolute thresholds for each impact sub-factor (value, score).
# Values below the first threshold get score 1; at or above the last get 5.
_MTTR_THRESHOLDS: list[tuple[float, int]] = [
    (0.01, 1),
    (15.0, 2),
    (30.0, 3),
    (60.0, 4),
]

_VOLUME_THRESHOLDS: list[tuple[float, int]] = [
    (0.5, 1),
    (1.0, 2),
    (3.0, 3),
    (5.0, 4),
]

_VOLATILITY_THRESHOLDS: list[tuple[float, int]] = [
    (1.5, 1),
    (3.0, 2),
    (10.0, 3),
    (50.0, 4),
]

_SLA_BREACH_RATE_THRESHOLDS: list[tuple[float, int]] = [
    (0.001, 1),
    (0.05, 2),
    (0.10, 3),
    (0.25, 4),
]

_STREAK_THRESHOLDS: list[tuple[float, int]] = [
    (1, 1),
    (2, 2),
    (4, 3),
    (6, 4),
]


def _threshold_score(value: float, thresholds: list[tuple[float, int]]) -> int:
    """Score a value against absolute thresholds.

    Args:
        value: The numeric value to score.
        thresholds: Ascending list of (cutoff, score) pairs.
            Values below the first cutoff get that score.
            Values at or above all cutoffs get 5.

    Returns:
        Integer score (1-5).
    """
    for cutoff, score in thresholds:
        if value < cutoff:
            return score
    return 5


def _score_likelihood(failed_rate: float) -> int:
    """Map failed_rate to a 1-5 likelihood score.

    Args:
        failed_rate: Ratio of failed to total executions (0.0-1.0).

    Returns:
        Integer score from 1 (Rare) to 5 (Almost Certain).
    """
    if math.isnan(failed_rate):
        return 1
    return _threshold_score(failed_rate, _LIKELIHOOD_THRESHOLDS)


def _score_impact(kpi: PipelineKPI) -> int:
    """Compute weighted impact score for a single pipeline using absolute thresholds.

    Sub-factors and weights:
        - MTTR (25%): recovery time severity.
        - Execution volume (20%): blast radius when failures occur.
        - Duration volatility (20%): unpredictability (p99/p50 ratio).
        - SLA breach rate (20%): proportion of runs exceeding SLA.
        - Failure streak (15%): persistence of consecutive failures.

    Args:
        kpi: Pipeline KPI metrics.

    Returns:
        Integer impact score (1-5).
    """
    mttr = kpi.mttr_minutes if kpi.mttr_minutes is not None else 0.0
    mttr_score = _threshold_score(mttr, _MTTR_THRESHOLDS)

    volume_score = _threshold_score(kpi.executions_per_day, _VOLUME_THRESHOLDS)

    volatility = (
        (kpi.p99_duration_min / kpi.p50_duration_min)
        if kpi.p50_duration_min > 0
        else 0.0
    )
    volatility_score = _threshold_score(volatility, _VOLATILITY_THRESHOLDS)

    total_runs = kpi.sum_failed + kpi.sum_success
    sla_breach_rate = kpi.sla_breach_count / total_runs if total_runs > 0 else 0.0
    sla_score = _threshold_score(sla_breach_rate, _SLA_BREACH_RATE_THRESHOLDS)

    streak_score = _threshold_score(float(kpi.max_failure_streak), _STREAK_THRESHOLDS)

    raw = (
        0.25 * mttr_score
        + 0.20 * volume_score
        + 0.20 * volatility_score
        + 0.20 * sla_score
        + 0.15 * streak_score
    )
    return max(1, min(5, round(raw)))


def _classify_risk_level(risk_score: int) -> str:
    """Map a risk score (1-25) to a named risk level.

    Args:
        risk_score: Product of likelihood and impact.

    Returns:
        One of "Low", "Medium", "High", "Critical".
    """
    for upper_bound, level in _RISK_LEVEL_BANDS:
        if risk_score <= upper_bound:
            return level
    return "Critical"


def calc_risk_scores(kpis: list[PipelineKPI]) -> list[PipelineRisk]:
    """Calculate ISO 31000 risk scores for a list of pipeline KPIs.

    Likelihood is based on absolute failed_rate thresholds.
    Impact is a weighted composite of 5 sub-factors (MTTR, volume,
    volatility, SLA breach rate, failure streak), each scored
    against absolute thresholds.

    Args:
        kpis: List of pipeline KPI metrics.

    Returns:
        List of PipelineRisk objects, one per input KPI.
    """
    if not kpis:
        return []

    results: list[PipelineRisk] = []
    for kpi in kpis:
        likelihood = _score_likelihood(kpi.failed_rate)
        impact = _score_impact(kpi)
        score = likelihood * impact
        results.append(
            PipelineRisk(
                name=kpi.name,
                likelihood=likelihood,
                impact=impact,
                risk_score=score,
                risk_level=_classify_risk_level(score),
            )
        )
    return results
