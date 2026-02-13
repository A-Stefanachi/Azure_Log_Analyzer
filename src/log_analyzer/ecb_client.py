"""ECB exchange rate client with daily file-based caching.

Fetches the latest USD -> target currency rate from the European Central
Bank public Data Portal API.  Results are cached locally for one calendar
day so the API is hit at most once per day per target currency.
"""

import csv
import io
from datetime import date, datetime, timezone
from pathlib import Path

import httpx
from loguru import logger

from log_analyzer.classes import ExchangeRateResult

_ECB_BASE = "https://data-api.ecb.europa.eu/service/data/EXR" "/D.{currency}.EUR.SP00.A"
_CACHE_DIR = Path(".cache")


def _cache_path(target_currency: str) -> Path:
    """Build a date-stamped cache file path for ECB rates."""
    today = date.today().isoformat()
    return _CACHE_DIR / f"ecb_rate_USD_{target_currency.upper()}_{today}.json"


def _fetch_eur_pair(
    client: httpx.Client,
    currency: str,
    timeout: float = 15.0,
) -> tuple[float, str] | None:
    """Fetch the latest EUR/{currency} observation from ECB CSV endpoint.

    Args:
        client: An open httpx.Client instance.
        currency: ISO currency code (e.g. "USD", "GBP").
        timeout: HTTP request timeout in seconds.

    Returns:
        Tuple of (obs_value, time_period) or None on failure.
    """
    url = _ECB_BASE.format(currency=currency.upper())
    params = {"lastNObservations": "1", "format": "csvdata"}

    response = client.get(url, params=params)
    response.raise_for_status()

    reader = csv.DictReader(io.StringIO(response.text))
    for row in reader:
        obs_value = float(row["OBS_VALUE"])
        time_period = row["TIME_PERIOD"]
        return obs_value, time_period

    return None


def fetch_ecb_rate(
    target_currency: str,
    timeout: float = 15.0,
) -> ExchangeRateResult | None:
    """Fetch the latest USD -> target_currency rate from the ECB.

    The ECB publishes EUR-based rates.  To get USD -> EUR we look up
    the EUR/USD rate and invert it: ``1 USD = 1 / (EUR/USD rate)``.

    For non-EUR targets (e.g. GBP):
    ``USD -> GBP = (EUR/GBP) / (EUR/USD)``.

    Args:
        target_currency: ISO currency code (e.g. "EUR", "GBP").
        timeout: HTTP request timeout in seconds.

    Returns:
        ExchangeRateResult with the resolved rate, or None if the
        ECB API is unreachable or the response cannot be parsed.
    """
    target = target_currency.upper()

    # Short-circuit: no conversion needed for USD
    if target == "USD":
        now = datetime.now(timezone.utc)
        return ExchangeRateResult(
            source_currency="USD",
            target_currency="USD",
            rate=1.0,
            ecb_date=now.strftime("%Y-%m-%d"),
            fetched_at=now.isoformat(),
        )

    # Check daily cache
    cache_file = _cache_path(target)
    if cache_file.exists():
        logger.debug("Using cached ECB rate from {}", cache_file)
        return ExchangeRateResult.model_validate_json(
            cache_file.read_text(encoding="utf-8")
        )

    fetched_at = datetime.now(timezone.utc).isoformat()

    try:
        with httpx.Client(timeout=timeout) as client:
            # Always need EUR/USD to convert from USD base
            eur_usd = _fetch_eur_pair(client, "USD")
            if eur_usd is None:
                logger.warning("ECB returned no data for EUR/USD")
                return None

            eur_usd_value, ecb_date = eur_usd

            if target == "EUR":
                rate = 1.0 / eur_usd_value
            else:
                eur_target = _fetch_eur_pair(client, target)
                if eur_target is None:
                    logger.warning("ECB returned no data for EUR/{}", target)
                    return None
                eur_target_value, ecb_date = eur_target
                rate = eur_target_value / eur_usd_value

            result = ExchangeRateResult(
                source_currency="USD",
                target_currency=target,
                rate=round(rate, 6),
                ecb_date=ecb_date,
                fetched_at=fetched_at,
            )

            # Persist cache
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(result.model_dump_json(indent=2), encoding="utf-8")
            logger.debug("Cached ECB rate to {}", cache_file)

            return result

    except (httpx.HTTPError, httpx.TimeoutException, KeyError, ValueError) as exc:
        logger.warning("ECB API unreachable: {}. Using config exchange_rate.", exc)
        return None
