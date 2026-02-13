"""Azure Retail Prices API client with file-based caching."""

import json
from datetime import date
from pathlib import Path

import httpx
from loguru import logger

from log_analyzer.classes import AdfRates, DbrRates

_BASE_URL = "https://prices.azure.com/api/retail/prices"
_CACHE_DIR = Path(".cache")

# ---------- Default fallback rates (pay-as-you-go, westeurope, USD) ----------

_DEFAULT_ADF_RATES = AdfRates(
    orchestration_rate=1.0,
    pipeline_activity_rate=0.005,
    diu_rate=0.25,
    external_activity_rate=0.0,
)

_DEFAULT_DBR_RATES: dict[str, DbrRates] = {
    "standard": DbrRates(
        job_compute_dbu_rate=0.15,
        all_purpose_dbu_rate=0.40,
    ),
    "premium": DbrRates(
        job_compute_dbu_rate=0.30,
        all_purpose_dbu_rate=0.55,
    ),
}


def _cache_path(service: str, region: str, currency: str) -> Path:
    """Build a date-stamped cache file path."""
    today = date.today().isoformat()
    safe_service = service.replace(" ", "_").lower()
    return _CACHE_DIR / f"prices_{safe_service}_{region}_{currency}_{today}.json"


class AzureRetailPricingClient:
    """Class-based client for the Azure Retail Prices API.

    Fetches retail prices for Azure services, caches results daily,
    and falls back to hardcoded defaults when the API is unreachable.

    Args:
        region: ARM region name (e.g. "westeurope").
        currency: ISO currency code (e.g. "USD", "EUR").
        timeout: HTTP request timeout in seconds.
    """

    def __init__(
        self,
        region: str = "westeurope",
        currency: str = "USD",
        timeout: float = 15.0,
    ) -> None:
        self._region = region
        self._currency = currency
        self._client = httpx.Client(timeout=timeout)

    def close(self) -> None:
        """Close the underlying HTTP client."""
        self._client.close()

    def __enter__(self) -> "AzureRetailPricingClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def fetch_prices(
        self,
        service_name: str,
        meter_filters: list[str] | None = None,
    ) -> list[dict]:
        """Fetch retail prices for a given Azure service.

        Queries the paginated API, handles NextPageLink, and caches
        the result locally for one day.

        Args:
            service_name: Azure service name (e.g. "Azure Data Factory v2").
            meter_filters: Optional list of meterName substrings to keep.

        Returns:
            List of price item dicts from the API.
        """
        # Always query in USD — the most complete dataset in the API.
        # Currency conversion is handled via exchange_rate in CostConfig.
        api_currency = "USD"
        cache_file = _cache_path(service_name, self._region, api_currency)
        if cache_file.exists():
            logger.debug("Using cached prices from {}", cache_file)
            return json.loads(cache_file.read_text(encoding="utf-8"))

        odata_filter = (
            f"serviceName eq '{service_name}' "
            f"and armRegionName eq '{self._region}' "
            f"and currencyCode eq '{api_currency}'"
        )

        items: list[dict] = []
        url: str | None = _BASE_URL
        params: dict[str, str] | None = {"$filter": odata_filter}

        try:
            while url:
                response = self._client.get(url, params=params)
                response.raise_for_status()
                data = response.json()
                items.extend(data.get("Items", []))
                url = data.get("NextPageLink")
                params = None  # NextPageLink already contains query params
        except (httpx.HTTPError, httpx.TimeoutException) as exc:
            logger.warning(
                "Azure Retail Prices API unreachable: {}. Using fallback rates.",
                exc,
            )
            return []

        if meter_filters:
            items = [
                item
                for item in items
                if any(f in item.get("meterName", "") for f in meter_filters)
            ]

        # Persist cache only when we received data — prevents a failed
        # query from blocking retries for an entire day.
        if items:
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(items, indent=2), encoding="utf-8")
            logger.debug("Cached {} price items to {}", len(items), cache_file)

        return items

    def _find_rate(self, items: list[dict], meter_name: str) -> float | None:
        """Find a specific meter's retail price from fetched items.

        Only considers Consumption-type, primary-or-any meter entries.
        """
        for item in items:
            if (
                item.get("meterName") == meter_name
                and item.get("type") == "Consumption"
            ):
                return float(item["retailPrice"])
        return None

    def get_adf_rates(self, use_managed_vnet: bool = False) -> AdfRates | None:
        """Fetch ADF pricing rates from the API.

        Args:
            use_managed_vnet: When True, resolve Managed VNet meters
                instead of Cloud IR meters.

        Returns:
            AdfRates with resolved prices, or None if API unreachable.
        """
        items = self.fetch_prices("Azure Data Factory v2")
        if not items:
            return None

        if use_managed_vnet:
            orch_meter = "Azure Managed VNET Orchestration Activity Run"
            activity_meter = "Azure Managed VNET Pipeline Activity"
            diu_meter = "Azure Managed VNET Data Movement"
            ext_meter = "Azure Managed VNET External Pipeline Activity"
        else:
            orch_meter = "Cloud Orchestration Activity Run"
            activity_meter = "Cloud Pipeline Activity"
            diu_meter = "Cloud Data Movement"
            ext_meter = None

        orchestration = self._find_rate(items, orch_meter)
        pipeline_activity = self._find_rate(items, activity_meter)
        diu = self._find_rate(items, diu_meter)
        external_activity = self._find_rate(items, ext_meter) if ext_meter else None

        # Fall back to defaults for any meter not found
        return AdfRates(
            orchestration_rate=(
                orchestration
                if orchestration is not None
                else _DEFAULT_ADF_RATES.orchestration_rate
            ),
            pipeline_activity_rate=(
                pipeline_activity
                if pipeline_activity is not None
                else _DEFAULT_ADF_RATES.pipeline_activity_rate
            ),
            diu_rate=(diu if diu is not None else _DEFAULT_ADF_RATES.diu_rate),
            external_activity_rate=(
                external_activity
                if external_activity is not None
                else _DEFAULT_ADF_RATES.external_activity_rate
            ),
        )

    def get_dbr_rates(self, tier: str = "standard") -> DbrRates | None:
        """Fetch Databricks pricing rates from the API.

        Args:
            tier: Databricks tier ("standard" or "premium").

        Returns:
            DbrRates with resolved prices, or None if API unreachable.
        """
        items = self.fetch_prices("Azure Databricks")
        if not items:
            return None

        tier_label = tier.capitalize()
        job_meter = f"{tier_label} Jobs Compute DBU"
        all_purpose_meter = f"{tier_label} All-purpose Compute DBU"

        job_rate = self._find_rate(items, job_meter)
        all_purpose_rate = self._find_rate(items, all_purpose_meter)

        fallback = _DEFAULT_DBR_RATES.get(tier.lower(), _DEFAULT_DBR_RATES["standard"])

        return DbrRates(
            job_compute_dbu_rate=(
                job_rate if job_rate is not None else fallback.job_compute_dbu_rate
            ),
            all_purpose_dbu_rate=(
                all_purpose_rate
                if all_purpose_rate is not None
                else fallback.all_purpose_dbu_rate
            ),
        )
