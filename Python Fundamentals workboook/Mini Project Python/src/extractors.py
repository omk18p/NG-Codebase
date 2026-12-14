"""
Data Extraction Module for Currency Exchange Rate Tracker.

Handles Frankfurter API currency catalog retrieval, target currency validation,
yearly date-window generation, raw JSON caching, HTTP retries (including HTTP 429
handling), and historical exchange rate extraction without transforming the
nested JSON responses.
"""

import json
import logging
import math
import os
import time
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
import requests

from src.exceptions import APIExtractionError, UnknownCurrencyError

logger = logging.getLogger(__name__)

# Retry backoff delays in seconds (2s, 4s, 8s) for transient failures
RETRY_DELAYS = (2, 4, 8)
POLITE_DELAY_SECONDS = 0.5


def year_windows(start_date, end_date):
    """Divide a date range into inclusive calendar-year (start, end) tuples."""
    if start_date > end_date:
        raise ValueError(
            f"Invalid date range: start_date ({start_date}) cannot be after end_date ({end_date})."
        )

    windows = []
    current_year = start_date.year

    while current_year <= end_date.year:
        if current_year == start_date.year:
            window_start = start_date
        else:
            window_start = date(current_year, 1, 1)

        if current_year == end_date.year:
            window_end = end_date
        else:
            window_end = date(current_year, 12, 31)

        windows.append((window_start, window_end))
        current_year = current_year + 1

    return windows


def read_json_cache(cache_path, required_keys=None):
    """
    Read and validate a JSON cache file.

    Returns None when the cache file does not exist (cache miss).
    Raises APIExtractionError if the file exists but is corrupted or malformed.
    """
    if not os.path.exists(cache_path):
        return None

    try:
        with open(cache_path, "r", encoding="utf-8") as file_handle:
            data = json.load(file_handle)
    except (OSError, ValueError) as error:
        raise APIExtractionError(
            f"Corrupted or unreadable cache file '{cache_path}': {error}"
        ) from error

    if not isinstance(data, dict) or len(data) == 0:
        raise APIExtractionError(
            f"Invalid cache data in '{cache_path}': expected a non-empty JSON object."
        )

    if required_keys:
        for key in required_keys:
            if key not in data:
                raise APIExtractionError(
                    f"Malformed cache file '{cache_path}': missing required key '{key}'."
                )

    return data


def write_json_cache(cache_path, data):
    """Write a JSON dictionary cleanly to disk using UTF-8 encoding."""
    parent_dir = os.path.dirname(cache_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    try:
        with open(cache_path, "w", encoding="utf-8") as file_handle:
            json.dump(data, file_handle, indent=2)
    except OSError as error:
        raise APIExtractionError(
            f"Failed to write cache file '{cache_path}': {error}"
        ) from error


def _parse_retry_after(header_value, fallback_seconds):
    """
    Parse an HTTP Retry-After header (numeric seconds or HTTP-date).

    Falls back to fallback_seconds when the header is missing, invalid, or in the past.
    """
    if header_value is None:
        return fallback_seconds

    cleaned = str(header_value).strip()
    if not cleaned:
        return fallback_seconds

    # 1. Try numeric delay in seconds (for example, "3")
    try:
        parsed_seconds = float(cleaned)
        if math.isfinite(parsed_seconds) and parsed_seconds > 0:
            return parsed_seconds
    except ValueError:
        pass

    # 2. Try HTTP-date format (for example, "Wed, 21 Oct 2015 07:28:00 GMT")
    try:
        retry_dt = parsedate_to_datetime(cleaned)
        if retry_dt is not None:
            if retry_dt.tzinfo is None:
                retry_dt = retry_dt.replace(tzinfo=timezone.utc)
            delay_seconds = (retry_dt - datetime.now(timezone.utc)).total_seconds()
            if delay_seconds > 0:
                return delay_seconds
    except (TypeError, ValueError, IndexError):
        pass

    return fallback_seconds


def _extract_error_detail(response):
    """Extract a readable error message from an unsuccessful API response."""
    try:
        payload = response.json()
        if isinstance(payload, dict) and "message" in payload:
            return str(payload["message"])
    except ValueError:
        pass

    text = getattr(response, "text", "")
    return text.strip() or f"HTTP {response.status_code}"


def fetch_with_retry(
    url,
    params=None,
    timeout=10,
    retry_delays=RETRY_DELAYS,
    polite_delay=POLITE_DELAY_SECONDS,
    request_func=None,
):
    """
    Send a GET request with timeout, HTTP 429 Retry-After support, and 2s/4s/8s retries.

    Returns the parsed JSON dictionary on HTTP 200.
    Raises APIExtractionError when retries are exhausted or a non-retryable error occurs.
    """
    http_get = request_func if request_func is not None else requests.get
    max_attempts = len(retry_delays) + 1

    for attempt in range(max_attempts):
        try:
            response = http_get(url, params=params, timeout=timeout)
        except requests.exceptions.RequestException as error:
            if attempt < len(retry_delays):
                wait_seconds = retry_delays[attempt]
                logger.warning(
                    "Network error on attempt %d/%d for %s: %s. Retrying in %ss.",
                    attempt + 1,
                    max_attempts,
                    url,
                    error,
                    wait_seconds,
                )
                time.sleep(wait_seconds)
                continue
            raise APIExtractionError(
                f"API request failed after {max_attempts} attempts for {url}: {error}"
            ) from error

        status_code = response.status_code

        if status_code == 200:
            try:
                data = response.json()
            except ValueError as error:
                raise APIExtractionError(
                    f"Malformed JSON response from {url}: {error}"
                ) from error

            if not isinstance(data, dict) or len(data) == 0:
                raise APIExtractionError(
                    f"Empty or unexpected JSON payload from {url}."
                )

            if polite_delay > 0:
                time.sleep(polite_delay)

            return data

        if status_code == 429:
            if attempt < len(retry_delays):
                retry_after_header = response.headers.get("Retry-After")
                wait_seconds = _parse_retry_after(
                    retry_after_header, retry_delays[attempt]
                )
                logger.warning(
                    "HTTP 429 rate limit received on attempt %d/%d for %s. Waiting %ss.",
                    attempt + 1,
                    max_attempts,
                    url,
                    wait_seconds,
                )
                time.sleep(wait_seconds)
                continue
            raise APIExtractionError(
                f"HTTP 429 rate limit exceeded after {max_attempts} attempts for {url}."
            )

        if 500 <= status_code < 600:
            if attempt < len(retry_delays):
                wait_seconds = retry_delays[attempt]
                logger.warning(
                    "Server error HTTP %d on attempt %d/%d for %s. Retrying in %ss.",
                    status_code,
                    attempt + 1,
                    max_attempts,
                    url,
                    wait_seconds,
                )
                time.sleep(wait_seconds)
                continue
            raise APIExtractionError(
                f"Server error HTTP {status_code} after {max_attempts} attempts for {url}."
            )

        # Non-retryable 4xx or unexpected status code
        detail = _extract_error_detail(response)
        logger.error("Non-retryable API error HTTP %d for %s: %s", status_code, url, detail)
        raise APIExtractionError(
            f"API error HTTP {status_code} for {url}: {detail}"
        )

    raise APIExtractionError(f"API request failed for {url}.")


def get_currencies_cache_path(raw_data_dir):
    """Return the standard cache file path for the Frankfurter currency catalog."""
    return os.path.join(raw_data_dir, "currencies.json")


def get_year_cache_path(raw_data_dir, base_currency, window_start, window_end):
    """Return a consistent cache file path for a yearly historical extraction window."""
    filename = f"rates_{base_currency}_{window_start.isoformat()}_{window_end.isoformat()}.json"
    return os.path.join(raw_data_dir, filename)


def _validate_currency_catalog(catalog, source_description):
    """Verify the currency catalog is a non-empty dict of non-empty string codes and names."""
    if not isinstance(catalog, dict) or len(catalog) == 0:
        raise APIExtractionError(
            f"Malformed currency catalog from {source_description}: expected a non-empty dictionary."
        )

    for code, name in catalog.items():
        if not isinstance(code, str) or not code.strip():
            raise APIExtractionError(
                f"Malformed currency catalog from {source_description}: currency code must be a non-empty string."
            )
        if not isinstance(name, str) or not name.strip():
            raise APIExtractionError(
                f"Malformed currency catalog from {source_description}: currency name for '{code}' must be a non-empty string."
            )


def fetch_currency_catalog(
    config,
    request_func=None,
    retry_delays=RETRY_DELAYS,
    polite_delay=POLITE_DELAY_SECONDS,
):
    """Retrieve the supported currency catalog from cache or the /currencies endpoint."""
    cache_path = get_currencies_cache_path(config["raw_data_dir"])

    if config["use_cache"]:
        cached_catalog = read_json_cache(cache_path)
        if cached_catalog is not None:
            _validate_currency_catalog(cached_catalog, cache_path)
            logger.info("Loaded currency catalog from cache: %s", cache_path)
            return cached_catalog

    url = f"{config['api_base_url']}/currencies"
    catalog = fetch_with_retry(
        url=url,
        params=None,
        timeout=config["request_timeout"],
        retry_delays=retry_delays,
        polite_delay=polite_delay,
        request_func=request_func,
    )
    _validate_currency_catalog(catalog, url)

    write_json_cache(cache_path, catalog)
    logger.info("Fetched and cached currency catalog at: %s", cache_path)
    return catalog


def validate_currencies(targets, catalog, base_currency=None):
    """
    Validate that base_currency (if given) and all target currencies exist in catalog.

    Raises UnknownCurrencyError listing any unsupported currency codes.
    """
    unsupported = []

    if base_currency and base_currency not in catalog:
        unsupported.append(base_currency)

    for code in targets:
        if code not in catalog and code not in unsupported:
            unsupported.append(code)

    if unsupported:
        raise UnknownCurrencyError(
            f"Unsupported currency code(s): {', '.join(unsupported)}. "
            "Not found in Frankfurter supported currencies."
        )

    return True


def _validate_historical_payload(data, source_description):
    """
    Validate the nested Frankfurter historical response structure without transforming it.

    Ensures base is a non-empty string, rates is a dict keyed by YYYY-MM-DD dates,
    and each date maps non-empty currency codes to finite positive numeric rates.
    """
    if not isinstance(data, dict):
        raise APIExtractionError(
            f"Malformed historical payload from {source_description}: expected dictionary."
        )

    base = data.get("base")
    if not isinstance(base, str) or not base.strip():
        raise APIExtractionError(
            f"Malformed historical payload from {source_description}: 'base' must be a non-empty string."
        )

    rates = data.get("rates")
    if not isinstance(rates, dict):
        raise APIExtractionError(
            f"Malformed historical payload from {source_description}: 'rates' must be a dictionary."
        )

    for date_key, daily_rates in rates.items():
        if not isinstance(date_key, str) or len(date_key) != 10:
            raise APIExtractionError(
                f"Malformed historical payload from {source_description}: invalid date key '{date_key}'."
            )
        try:
            parsed_date = datetime.strptime(date_key, "%Y-%m-%d")
        except ValueError as error:
            raise APIExtractionError(
                f"Malformed historical payload from {source_description}: invalid ISO date '{date_key}'."
            ) from error
        if parsed_date.strftime("%Y-%m-%d") != date_key:
            raise APIExtractionError(
                f"Malformed historical payload from {source_description}: date key '{date_key}' must match YYYY-MM-DD."
            )

        if not isinstance(daily_rates, dict):
            raise APIExtractionError(
                f"Malformed historical payload from {source_description}: rates for '{date_key}' must be a dictionary."
            )

        for currency_code, rate_value in daily_rates.items():
            if not isinstance(currency_code, str) or not currency_code.strip():
                raise APIExtractionError(
                    f"Malformed historical payload from {source_description}: currency code on '{date_key}' must be a non-empty string."
                )

            if (
                isinstance(rate_value, bool)
                or not isinstance(rate_value, (int, float))
                or not math.isfinite(rate_value)
                or rate_value <= 0
            ):
                raise APIExtractionError(
                    f"Malformed historical payload from {source_description}: rate for '{currency_code}' on '{date_key}' must be a finite positive number."
                )


def fetch_historical_year(
    config,
    window_start,
    window_end,
    request_func=None,
    retry_delays=RETRY_DELAYS,
    polite_delay=POLITE_DELAY_SECONDS,
):
    """Fetch one calendar-year window from cache or the Frankfurter time-series API."""
    cache_path = get_year_cache_path(
        config["raw_data_dir"],
        config["base_currency"],
        window_start,
        window_end,
    )

    if config["use_cache"]:
        cached_data = read_json_cache(cache_path, required_keys=("base", "rates"))
        if cached_data is not None:
            _validate_historical_payload(cached_data, cache_path)
            logger.info("Loaded historical rates from cache: %s", cache_path)
            return cached_data

    url = f"{config['api_base_url']}/{window_start.isoformat()}..{window_end.isoformat()}"
    params = {
        "base": config["base_currency"],
        "symbols": ",".join(config["targets"]),
    }

    data = fetch_with_retry(
        url=url,
        params=params,
        timeout=config["request_timeout"],
        retry_delays=retry_delays,
        polite_delay=polite_delay,
        request_func=request_func,
    )
    _validate_historical_payload(data, url)

    write_json_cache(cache_path, data)
    logger.info("Fetched and cached historical rates at: %s", cache_path)
    return data


def extract_historical_rates(
    config,
    request_func=None,
    retry_delays=RETRY_DELAYS,
    polite_delay=POLITE_DELAY_SECONDS,
):
    """
    Validate target currencies against /currencies and extract raw yearly JSON payloads.

    Raises UnknownCurrencyError before any historical time-series request if validation fails.
    """
    catalog = fetch_currency_catalog(
        config,
        request_func=request_func,
        retry_delays=retry_delays,
        polite_delay=polite_delay,
    )
    validate_currencies(
        targets=config["targets"],
        catalog=catalog,
        base_currency=config["base_currency"],
    )

    windows = year_windows(config["start_date"], config["end_date"])
    yearly_responses = []

    for window_start, window_end in windows:
        year_data = fetch_historical_year(
            config=config,
            window_start=window_start,
            window_end=window_end,
            request_func=request_func,
            retry_delays=retry_delays,
            polite_delay=polite_delay,
        )
        yearly_responses.append(year_data)

    return yearly_responses
