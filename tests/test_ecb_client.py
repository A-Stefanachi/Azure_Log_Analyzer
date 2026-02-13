"""Tests for the ECB exchange rate client."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx

from log_analyzer.ecb_client import _cache_path, fetch_ecb_rate

# ---------- Sample CSV responses ----------

_EUR_USD_CSV = """\
KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE,OBS_STATUS,OBS_CONF,OBS_PRE_BREAK,OBS_COM
EXR.D.USD.EUR.SP00.A,D,USD,EUR,SP00,A,2026-02-11,1.0385,A,F,,
"""

_EUR_GBP_CSV = """\
KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE,OBS_STATUS,OBS_CONF,OBS_PRE_BREAK,OBS_COM
EXR.D.GBP.EUR.SP00.A,D,GBP,EUR,SP00,A,2026-02-11,0.8310,A,F,,
"""


def _mock_response(text: str, status_code: int = 200) -> MagicMock:
    """Build a mock httpx.Response."""
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status_code
    resp.text = text
    resp.raise_for_status = MagicMock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            "error", request=MagicMock(), response=resp
        )
    return resp


# ---------- Tests ----------


class TestFetchEcbRateUsd:
    """USD target should return rate=1.0 without any HTTP call."""

    def test_usd_target_returns_rate_one(self) -> None:
        result = fetch_ecb_rate("USD")
        assert result is not None
        assert result.rate == 1.0
        assert result.source_currency == "USD"
        assert result.target_currency == "USD"

    def test_usd_target_has_date_and_timestamp(self) -> None:
        result = fetch_ecb_rate("USD")
        assert result is not None
        assert len(result.ecb_date) == 10  # YYYY-MM-DD
        assert "T" in result.fetched_at  # ISO timestamp


class TestFetchEcbRateEur:
    """EUR target should fetch the EUR/USD pair and invert."""

    @patch("log_analyzer.ecb_client.httpx.Client")
    def test_fetches_and_parses_csv_response(
        self, mock_client_cls: MagicMock, tmp_path: Path
    ) -> None:
        mock_client = MagicMock()
        mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
        mock_client.get.return_value = _mock_response(_EUR_USD_CSV)

        with patch("log_analyzer.ecb_client._CACHE_DIR", tmp_path):
            result = fetch_ecb_rate("EUR")

        assert result is not None
        assert result.source_currency == "USD"
        assert result.target_currency == "EUR"
        # 1 USD = 1 / 1.0385 EUR ≈ 0.962928
        assert abs(result.rate - (1.0 / 1.0385)) < 0.0001
        assert result.ecb_date == "2026-02-11"

    @patch("log_analyzer.ecb_client.httpx.Client")
    def test_returns_none_on_http_error(
        self, mock_client_cls: MagicMock, tmp_path: Path
    ) -> None:
        mock_client = MagicMock()
        mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
        mock_client.get.side_effect = httpx.HTTPError("timeout")

        with patch("log_analyzer.ecb_client._CACHE_DIR", tmp_path):
            result = fetch_ecb_rate("EUR")
        assert result is None


class TestFetchEcbRateNonEur:
    """Non-EUR target needs two fetches: EUR/USD and EUR/target."""

    @patch("log_analyzer.ecb_client.httpx.Client")
    def test_non_eur_target_fetches_two_pairs(
        self, mock_client_cls: MagicMock, tmp_path: Path
    ) -> None:
        mock_client = MagicMock()
        mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)

        # First call -> EUR/USD, second call -> EUR/GBP
        mock_client.get.side_effect = [
            _mock_response(_EUR_USD_CSV),
            _mock_response(_EUR_GBP_CSV),
        ]

        with patch("log_analyzer.ecb_client._CACHE_DIR", tmp_path):
            result = fetch_ecb_rate("GBP")

        assert result is not None
        assert result.target_currency == "GBP"
        # USD -> GBP = EUR_GBP / EUR_USD = 0.8310 / 1.0385
        expected = 0.8310 / 1.0385
        assert abs(result.rate - expected) < 0.0001
        assert mock_client.get.call_count == 2


class TestCaching:
    """Cached results should be reused within the same day."""

    @patch("log_analyzer.ecb_client.httpx.Client")
    def test_caches_result_for_one_day(
        self, mock_client_cls: MagicMock, tmp_path: Path
    ) -> None:
        mock_client = MagicMock()
        mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
        mock_client.get.return_value = _mock_response(_EUR_USD_CSV)

        with patch("log_analyzer.ecb_client._CACHE_DIR", tmp_path):
            # First call fetches from API
            result1 = fetch_ecb_rate("EUR")
            assert result1 is not None
            assert mock_client.get.call_count == 1

            # Second call should use cache (no new HTTP call)
            result2 = fetch_ecb_rate("EUR")
            assert result2 is not None
            assert mock_client.get.call_count == 1  # still 1
            assert result2.rate == result1.rate

    def test_cache_path_contains_currency_and_date(self) -> None:
        path = _cache_path("EUR")
        assert "EUR" in str(path)
        assert ".json" in str(path)

    @patch("log_analyzer.ecb_client.httpx.Client")
    def test_empty_response_not_cached(
        self, mock_client_cls: MagicMock, tmp_path: Path
    ) -> None:
        """When API fails, nothing should be cached."""
        mock_client = MagicMock()
        mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client)
        mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
        mock_client.get.side_effect = httpx.HTTPError("timeout")

        with patch("log_analyzer.ecb_client._CACHE_DIR", tmp_path):
            result = fetch_ecb_rate("EUR")
            assert result is None
            # No cache files should exist
            assert list(tmp_path.glob("*.json")) == []
