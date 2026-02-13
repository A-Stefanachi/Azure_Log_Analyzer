"""Tests for the Azure Retail Prices API client."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx

from log_analyzer.pricing_client import (
    _DEFAULT_ADF_RATES,
    _DEFAULT_DBR_RATES,
    AzureRetailPricingClient,
    _cache_path,
)

# ---------- Fixtures ----------


def _make_api_response(items: list[dict], next_page: str | None = None) -> dict:
    """Build a minimal Azure Retail Prices API response body."""
    return {
        "BillingCurrency": "USD",
        "Items": items,
        "NextPageLink": next_page,
        "Count": len(items),
    }


_ADF_ORCHESTRATION_ITEM = {
    "meterName": "Cloud Orchestration Activity Run",
    "retailPrice": 1.0,
    "unitOfMeasure": "1K",
    "type": "Consumption",
    "currencyCode": "USD",
}

_ADF_PIPELINE_ACTIVITY_ITEM = {
    "meterName": "Cloud Pipeline Activity",
    "retailPrice": 0.005,
    "unitOfMeasure": "1K",
    "type": "Consumption",
    "currencyCode": "USD",
}

_ADF_DIU_ITEM = {
    "meterName": "Cloud Data Movement",
    "retailPrice": 0.25,
    "unitOfMeasure": "1 Hour",
    "type": "Consumption",
    "currencyCode": "USD",
}

_DBR_STANDARD_JOB_ITEM = {
    "meterName": "Standard Jobs Compute DBU",
    "retailPrice": 0.15,
    "unitOfMeasure": "1 Hour",
    "type": "Consumption",
    "currencyCode": "USD",
}

_DBR_STANDARD_ALL_PURPOSE_ITEM = {
    "meterName": "Standard All-purpose Compute DBU",
    "retailPrice": 0.40,
    "unitOfMeasure": "1 Hour",
    "type": "Consumption",
    "currencyCode": "USD",
}

_DBR_PREMIUM_JOB_ITEM = {
    "meterName": "Premium Jobs Compute DBU",
    "retailPrice": 0.30,
    "unitOfMeasure": "1 Hour",
    "type": "Consumption",
    "currencyCode": "USD",
}

_DBR_PREMIUM_ALL_PURPOSE_ITEM = {
    "meterName": "Premium All-purpose Compute DBU",
    "retailPrice": 0.55,
    "unitOfMeasure": "1 Hour",
    "type": "Consumption",
    "currencyCode": "USD",
}

_ADF_MVNET_ORCHESTRATION_ITEM = {
    "meterName": "Azure Managed VNET Orchestration Activity Run",
    "retailPrice": 1.50,
    "unitOfMeasure": "1K",
    "type": "Consumption",
    "currencyCode": "USD",
}

_ADF_MVNET_PIPELINE_ACTIVITY_ITEM = {
    "meterName": "Azure Managed VNET Pipeline Activity",
    "retailPrice": 1.00,
    "unitOfMeasure": "1 Hour",
    "type": "Consumption",
    "currencyCode": "USD",
}

_ADF_MVNET_DATA_MOVEMENT_ITEM = {
    "meterName": "Azure Managed VNET Data Movement",
    "retailPrice": 0.25,
    "unitOfMeasure": "1 Hour",
    "type": "Consumption",
    "currencyCode": "USD",
}

_ADF_MVNET_EXTERNAL_ACTIVITY_ITEM = {
    "meterName": "Azure Managed VNET External Pipeline Activity",
    "retailPrice": 1.00,
    "unitOfMeasure": "1 Hour",
    "type": "Consumption",
    "currencyCode": "USD",
}


# ---------- Cache path ----------


class TestCachePath:
    def test_contains_date_and_service(self) -> None:
        path = _cache_path("Azure Databricks", "westeurope", "USD")
        assert "azure_databricks" in path.name
        assert "westeurope" in path.name
        assert "USD" in path.name
        assert path.suffix == ".json"


# ---------- fetch_prices ----------


class TestFetchPrices:
    def test_returns_items_from_api(self) -> None:
        """Successful API call returns parsed items."""
        mock_response = MagicMock()
        mock_response.json.return_value = _make_api_response([_ADF_ORCHESTRATION_ITEM])
        mock_response.raise_for_status = MagicMock()

        with (
            patch.object(httpx.Client, "get", return_value=mock_response),
            patch(
                "log_analyzer.pricing_client._cache_path",
                return_value=Path("/nonexistent/cache.json"),
            ),
            patch("pathlib.Path.exists", return_value=False),
            patch("pathlib.Path.mkdir"),
            patch("pathlib.Path.write_text"),
        ):
            client = AzureRetailPricingClient()
            items = client.fetch_prices("Azure Data Factory v2")

        assert len(items) == 1
        assert items[0]["meterName"] == "Cloud Orchestration Activity Run"

    def test_handles_pagination(self) -> None:
        """Follows NextPageLink for multi-page results."""
        page1 = MagicMock()
        page1.json.return_value = _make_api_response(
            [_ADF_ORCHESTRATION_ITEM], next_page="https://prices.azure.com/page2"
        )
        page1.raise_for_status = MagicMock()

        page2 = MagicMock()
        page2.json.return_value = _make_api_response([_ADF_DIU_ITEM])
        page2.raise_for_status = MagicMock()

        with (
            patch.object(httpx.Client, "get", side_effect=[page1, page2]),
            patch(
                "log_analyzer.pricing_client._cache_path",
                return_value=Path("/nonexistent/cache.json"),
            ),
            patch("pathlib.Path.exists", return_value=False),
            patch("pathlib.Path.mkdir"),
            patch("pathlib.Path.write_text"),
        ):
            client = AzureRetailPricingClient()
            items = client.fetch_prices("Azure Data Factory v2")

        assert len(items) == 2

    def test_returns_empty_on_http_error(self) -> None:
        """Returns empty list when API is unreachable."""
        with (
            patch.object(
                httpx.Client,
                "get",
                side_effect=httpx.ConnectError("Connection refused"),
            ),
            patch(
                "log_analyzer.pricing_client._cache_path",
                return_value=Path("/nonexistent/cache.json"),
            ),
            patch("pathlib.Path.exists", return_value=False),
        ):
            client = AzureRetailPricingClient()
            items = client.fetch_prices("Azure Data Factory v2")

        assert items == []

    def test_uses_cache_when_available(self, tmp_path: Path) -> None:
        """Reads from cache file instead of calling API."""
        cached_items = [_ADF_ORCHESTRATION_ITEM, _ADF_DIU_ITEM]
        cache_file = tmp_path / "cached.json"
        cache_file.write_text(json.dumps(cached_items), encoding="utf-8")

        with patch(
            "log_analyzer.pricing_client._cache_path",
            return_value=cache_file,
        ):
            client = AzureRetailPricingClient()
            items = client.fetch_prices("Azure Data Factory v2")

        assert len(items) == 2
        assert items[0]["meterName"] == "Cloud Orchestration Activity Run"

    def test_meter_filters(self) -> None:
        """Filters items by meterName when meter_filters provided."""
        mock_response = MagicMock()
        mock_response.json.return_value = _make_api_response(
            [_ADF_ORCHESTRATION_ITEM, _ADF_DIU_ITEM, _ADF_PIPELINE_ACTIVITY_ITEM]
        )
        mock_response.raise_for_status = MagicMock()

        with (
            patch.object(httpx.Client, "get", return_value=mock_response),
            patch(
                "log_analyzer.pricing_client._cache_path",
                return_value=Path("/nonexistent/cache.json"),
            ),
            patch("pathlib.Path.exists", return_value=False),
            patch("pathlib.Path.mkdir"),
            patch("pathlib.Path.write_text"),
        ):
            client = AzureRetailPricingClient()
            items = client.fetch_prices(
                "Azure Data Factory v2",
                meter_filters=["Orchestration"],
            )

        assert len(items) == 1
        assert items[0]["meterName"] == "Cloud Orchestration Activity Run"

    def test_empty_response_not_cached(self) -> None:
        """Empty API responses should not be written to cache."""
        mock_response = MagicMock()
        mock_response.json.return_value = _make_api_response([])
        mock_response.raise_for_status = MagicMock()

        write_mock = MagicMock()

        with (
            patch.object(httpx.Client, "get", return_value=mock_response),
            patch(
                "log_analyzer.pricing_client._cache_path",
                return_value=Path("/nonexistent/cache.json"),
            ),
            patch("pathlib.Path.exists", return_value=False),
            patch("pathlib.Path.mkdir"),
            patch("pathlib.Path.write_text", write_mock),
        ):
            client = AzureRetailPricingClient()
            items = client.fetch_prices("Azure Data Factory v2")

        assert items == []
        write_mock.assert_not_called()

    def test_always_queries_usd(self) -> None:
        """Client always queries USD regardless of constructor currency."""
        mock_response = MagicMock()
        mock_response.json.return_value = _make_api_response([_ADF_ORCHESTRATION_ITEM])
        mock_response.raise_for_status = MagicMock()

        get_mock = MagicMock(return_value=mock_response)

        with (
            patch.object(httpx.Client, "get", get_mock),
            patch(
                "log_analyzer.pricing_client._cache_path",
                return_value=Path("/nonexistent/cache.json"),
            ),
            patch("pathlib.Path.exists", return_value=False),
            patch("pathlib.Path.mkdir"),
            patch("pathlib.Path.write_text"),
        ):
            client = AzureRetailPricingClient(currency="EUR")
            client.fetch_prices("Azure Data Factory v2")

        # Verify the OData filter uses USD, not EUR
        call_args = get_mock.call_args
        odata = call_args.kwargs.get("params", call_args[1].get("params", {}))
        assert "USD" in odata.get("$filter", "")


# ---------- get_adf_rates ----------


class TestGetAdfRates:
    def test_parses_adf_rates(self) -> None:
        """Extracts ADF rates from API items (Cloud IR)."""
        all_items = [
            _ADF_ORCHESTRATION_ITEM,
            _ADF_PIPELINE_ACTIVITY_ITEM,
            _ADF_DIU_ITEM,
        ]

        with patch.object(
            AzureRetailPricingClient, "fetch_prices", return_value=all_items
        ):
            client = AzureRetailPricingClient()
            rates = client.get_adf_rates()

        assert rates is not None
        assert rates.orchestration_rate == 1.0
        assert rates.pipeline_activity_rate == 0.005
        assert rates.diu_rate == 0.25
        assert rates.external_activity_rate == 0.0

    def test_returns_none_when_api_unreachable(self) -> None:
        """Returns None when fetch_prices returns empty."""
        with patch.object(AzureRetailPricingClient, "fetch_prices", return_value=[]):
            client = AzureRetailPricingClient()
            rates = client.get_adf_rates()

        assert rates is None

    def test_partial_meters_use_defaults(self) -> None:
        """Missing meters fall back to default values."""
        with patch.object(
            AzureRetailPricingClient,
            "fetch_prices",
            return_value=[_ADF_ORCHESTRATION_ITEM],
        ):
            client = AzureRetailPricingClient()
            rates = client.get_adf_rates()

        assert rates is not None
        assert rates.orchestration_rate == 1.0
        assert rates.pipeline_activity_rate == _DEFAULT_ADF_RATES.pipeline_activity_rate
        assert rates.diu_rate == _DEFAULT_ADF_RATES.diu_rate
        assert rates.external_activity_rate == 0.0

    def test_managed_vnet_parses_all_meters(self) -> None:
        """Extracts Managed VNet rates including external activity."""
        all_items = [
            _ADF_MVNET_ORCHESTRATION_ITEM,
            _ADF_MVNET_PIPELINE_ACTIVITY_ITEM,
            _ADF_MVNET_DATA_MOVEMENT_ITEM,
            _ADF_MVNET_EXTERNAL_ACTIVITY_ITEM,
        ]

        with patch.object(
            AzureRetailPricingClient, "fetch_prices", return_value=all_items
        ):
            client = AzureRetailPricingClient()
            rates = client.get_adf_rates(use_managed_vnet=True)

        assert rates is not None
        assert rates.orchestration_rate == 1.50
        assert rates.pipeline_activity_rate == 1.00
        assert rates.diu_rate == 0.25
        assert rates.external_activity_rate == 1.00

    def test_managed_vnet_partial_meters_use_defaults(self) -> None:
        """Missing Managed VNet meters fall back to default values."""
        with patch.object(
            AzureRetailPricingClient,
            "fetch_prices",
            return_value=[_ADF_MVNET_ORCHESTRATION_ITEM],
        ):
            client = AzureRetailPricingClient()
            rates = client.get_adf_rates(use_managed_vnet=True)

        assert rates is not None
        assert rates.orchestration_rate == 1.50
        assert rates.pipeline_activity_rate == _DEFAULT_ADF_RATES.pipeline_activity_rate
        assert rates.diu_rate == _DEFAULT_ADF_RATES.diu_rate
        assert rates.external_activity_rate == 0.0


# ---------- get_dbr_rates ----------


class TestGetDbrRates:
    def test_parses_standard_dbr_rates(self) -> None:
        """Extracts standard tier DBR rates."""
        all_items = [_DBR_STANDARD_JOB_ITEM, _DBR_STANDARD_ALL_PURPOSE_ITEM]

        with patch.object(
            AzureRetailPricingClient, "fetch_prices", return_value=all_items
        ):
            client = AzureRetailPricingClient()
            rates = client.get_dbr_rates(tier="standard")

        assert rates is not None
        assert rates.job_compute_dbu_rate == 0.15
        assert rates.all_purpose_dbu_rate == 0.40

    def test_parses_premium_dbr_rates(self) -> None:
        """Extracts premium tier DBR rates."""
        all_items = [_DBR_PREMIUM_JOB_ITEM, _DBR_PREMIUM_ALL_PURPOSE_ITEM]

        with patch.object(
            AzureRetailPricingClient, "fetch_prices", return_value=all_items
        ):
            client = AzureRetailPricingClient()
            rates = client.get_dbr_rates(tier="premium")

        assert rates is not None
        assert rates.job_compute_dbu_rate == 0.30
        assert rates.all_purpose_dbu_rate == 0.55

    def test_returns_none_when_api_unreachable(self) -> None:
        """Returns None when fetch_prices returns empty."""
        with patch.object(AzureRetailPricingClient, "fetch_prices", return_value=[]):
            client = AzureRetailPricingClient()
            rates = client.get_dbr_rates()

        assert rates is None

    def test_partial_meters_use_defaults(self) -> None:
        """Missing meters fall back to default values."""
        with patch.object(
            AzureRetailPricingClient,
            "fetch_prices",
            return_value=[_DBR_STANDARD_JOB_ITEM],
        ):
            client = AzureRetailPricingClient()
            rates = client.get_dbr_rates(tier="standard")

        assert rates is not None
        assert rates.job_compute_dbu_rate == 0.15
        assert (
            rates.all_purpose_dbu_rate
            == _DEFAULT_DBR_RATES["standard"].all_purpose_dbu_rate
        )


# ---------- Context manager ----------


class TestContextManager:
    def test_context_manager(self) -> None:
        """Client can be used as a context manager."""
        with AzureRetailPricingClient() as client:
            assert client is not None
