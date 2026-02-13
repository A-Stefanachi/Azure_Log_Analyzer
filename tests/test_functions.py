"""Tests for shared utility functions."""

from datetime import datetime

import pandas as pd
import pytest

from log_analyzer.functions import (
    calc_failed_rate,
    calc_failure_streak,
    calc_mttr,
    calc_percentiles,
    classify_business_hours,
    detect_environment,
    is_user_identity,
    parse_resource_id,
    safe_json_parse,
)

KEYWORDS = ["DEV", "PRD", "PROD", "ACC", "TST", "TEST", "UAT"]


# ---------- detect_environment ----------


class TestDetectEnvironment:
    def test_finds_prd(self) -> None:
        assert detect_environment("contoso-adf-analytics-001-prd", KEYWORDS) == "PRD"

    def test_finds_dev(self) -> None:
        assert detect_environment("factory-DEV-001", KEYWORDS) == "DEV"

    def test_unknown_when_no_match(self) -> None:
        assert detect_environment("factory-staging", KEYWORDS) == "Unknown"

    def test_case_insensitive(self) -> None:
        assert detect_environment("my-factory-uat-west", KEYWORDS) == "UAT"

    def test_empty_name(self) -> None:
        assert detect_environment("", KEYWORDS) == "Unknown"


# ---------- parse_resource_id ----------


class TestParseResourceId:
    def test_extract_resource_group(self) -> None:
        rid = "/SUBSCRIPTIONS/abc/RESOURCEGROUPS/RG-CONTOSO-ANALYTICS-PRD/PROVIDERS/MICROSOFT.DATAFACTORY/FACTORIES/my-factory"
        assert parse_resource_id(rid, "RESOURCEGROUPS") == "RG-CONTOSO-ANALYTICS-PRD"

    def test_extract_factory(self) -> None:
        rid = "/SUBSCRIPTIONS/abc/RESOURCEGROUPS/rg/PROVIDERS/MICROSOFT.DATAFACTORY/FACTORIES/my-factory"
        assert parse_resource_id(rid, "FACTORIES") == "my-factory"

    def test_extract_workspace(self) -> None:
        rid = "/subscriptions/abc/resourcegroups/rg/providers/microsoft.databricks/workspaces/my-ws"
        assert parse_resource_id(rid, "WORKSPACES") == "my-ws"

    def test_key_not_found(self) -> None:
        rid = "/SUBSCRIPTIONS/abc/RESOURCEGROUPS/rg"
        assert parse_resource_id(rid, "FACTORIES") == "Unknown"

    def test_empty_string(self) -> None:
        assert parse_resource_id("", "FACTORIES") == "Unknown"


# ---------- safe_json_parse ----------


class TestSafeJsonParse:
    def test_valid_json(self) -> None:
        result = safe_json_parse('{"Owner": "TeamA"}')
        assert result == {"Owner": "TeamA"}

    def test_invalid_json(self) -> None:
        result = safe_json_parse("not json")
        assert result == {}

    def test_empty_string(self) -> None:
        result = safe_json_parse("")
        assert result == {}

    def test_none_input(self) -> None:
        result = safe_json_parse(None)  # type: ignore[arg-type]
        assert result == {}


# ---------- calc_failed_rate ----------


class TestCalcFailedRate:
    def test_normal_rate(self) -> None:
        assert calc_failed_rate(2, 8) == pytest.approx(0.2)

    def test_zero_total(self) -> None:
        assert calc_failed_rate(0, 0) != calc_failed_rate(0, 0)  # NaN != NaN

    def test_all_failed(self) -> None:
        assert calc_failed_rate(10, 0) == pytest.approx(1.0)

    def test_none_failed(self) -> None:
        assert calc_failed_rate(0, 10) == pytest.approx(0.0)


# ---------- calc_percentiles ----------


class TestCalcPercentiles:
    def test_basic_series(self) -> None:
        series = pd.Series(range(1, 101))
        p50, p90, p99 = calc_percentiles(series)
        assert p50 == pytest.approx(50.5, abs=1)
        assert p90 == pytest.approx(90.1, abs=1)
        assert p99 == pytest.approx(99.01, abs=1)

    def test_single_value(self) -> None:
        series = pd.Series([42.0])
        p50, p90, p99 = calc_percentiles(series)
        assert p50 == pytest.approx(42.0)

    def test_empty_series(self) -> None:
        series = pd.Series([], dtype=float)
        p50, p90, p99 = calc_percentiles(series)
        assert pd.isna(p50)


# ---------- calc_failure_streak ----------


class TestCalcFailureStreak:
    def test_basic_streak(self) -> None:
        statuses = ["Succeeded", "Failed", "Failed", "Failed", "Succeeded"]
        assert calc_failure_streak(statuses) == 3

    def test_no_failures(self) -> None:
        statuses = ["Succeeded", "Succeeded", "Succeeded"]
        assert calc_failure_streak(statuses) == 0

    def test_all_failures(self) -> None:
        statuses = ["Failed", "Failed", "Failed"]
        assert calc_failure_streak(statuses) == 3

    def test_empty_list(self) -> None:
        assert calc_failure_streak([]) == 0

    def test_alternating(self) -> None:
        statuses = ["Failed", "Succeeded", "Failed", "Succeeded"]
        assert calc_failure_streak(statuses) == 1


# ---------- calc_mttr ----------


class TestCalcMttr:
    def test_basic_mttr(self) -> None:
        df = pd.DataFrame(
            {
                "time": pd.to_datetime(
                    [
                        "2026-01-01 10:00",
                        "2026-01-01 10:30",
                        "2026-01-01 11:00",
                    ]
                ),
                "status": ["Failed", "Failed", "Succeeded"],
            }
        )
        mttr = calc_mttr(df, "time", "status")
        assert mttr == pytest.approx(60.0)

    def test_no_failure(self) -> None:
        df = pd.DataFrame(
            {
                "time": pd.to_datetime(["2026-01-01 10:00"]),
                "status": ["Succeeded"],
            }
        )
        assert calc_mttr(df, "time", "status") is None

    def test_no_recovery(self) -> None:
        df = pd.DataFrame(
            {
                "time": pd.to_datetime(["2026-01-01 10:00", "2026-01-01 10:30"]),
                "status": ["Failed", "Failed"],
            }
        )
        assert calc_mttr(df, "time", "status") is None


# ---------- classify_business_hours ----------


class TestClassifyBusinessHours:
    def test_within_hours_weekday(self) -> None:
        dt = datetime(2026, 2, 10, 12, 0)  # Tuesday noon
        assert classify_business_hours(dt, 7, 19, weekdays_only=True) is True

    def test_outside_hours_weekday(self) -> None:
        dt = datetime(2026, 2, 10, 5, 0)  # Tuesday 5am
        assert classify_business_hours(dt, 7, 19, weekdays_only=True) is False

    def test_weekend_excluded(self) -> None:
        dt = datetime(2026, 2, 8, 12, 0)  # Sunday noon
        assert classify_business_hours(dt, 7, 19, weekdays_only=True) is False

    def test_weekend_included(self) -> None:
        dt = datetime(2026, 2, 8, 12, 0)  # Sunday noon
        assert classify_business_hours(dt, 7, 19, weekdays_only=False) is True


# ---------- is_user_identity ----------


class TestIsUserIdentity:
    _user = [r"^[a-zA-Z].*\.[a-zA-Z].*@"]
    _sp = [r"^[0-9a-f]{8}-"]

    def test_human_email_is_user(self) -> None:
        assert is_user_identity("john.doe@company.com", self._user, self._sp) is True

    def test_uuid_is_not_user(self) -> None:
        assert (
            is_user_identity(
                "a1b2c3d4-e5f6-7890-abcd-ef1234567890", self._user, self._sp
            )
            is False
        )

    def test_sp_takes_precedence_over_user_pattern(self) -> None:
        """A UUID-like email should not be flagged as user even if it has a dot."""
        assert (
            is_user_identity("a1b2c3d4-app.name@tenant", self._user, self._sp) is False
        )

    def test_empty_email_is_not_user(self) -> None:
        assert is_user_identity("", self._user, self._sp) is False

    def test_unknown_is_not_user(self) -> None:
        assert is_user_identity("unknown", self._user, self._sp) is False

    def test_single_name_email_not_user(self) -> None:
        """admin@company.com has no dot before @ — not matched by default."""
        assert is_user_identity("admin@company.com", self._user, self._sp) is False

    def test_firstname_dot_lastname_is_user(self) -> None:
        assert (
            is_user_identity("alice.wonderland@corp.net", self._user, self._sp) is True
        )
