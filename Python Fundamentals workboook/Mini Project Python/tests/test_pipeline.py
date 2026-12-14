"""
Tests for Milestone 3 (Parts 1 & 2): Configuration, Exceptions, and API Extraction.

Uses plain `assert` statements and runs directly with:
    python tests/test_pipeline.py
"""

import json
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
import requests

# Ensure the project root directory is on sys.path so `src` imports work
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.config import load_config, parse_bool, parse_date, parse_targets, validate_config
from src.exceptions import APIExtractionError, DataValidationError, UnknownCurrencyError
from src.extractors import (
    _parse_retry_after,
    extract_historical_rates,
    fetch_currency_catalog,
    fetch_historical_year,
    fetch_with_retry,
    get_currencies_cache_path,
    get_year_cache_path,
    read_json_cache,
    validate_currencies,
    year_windows,
)


def test_load_config_from_env():
    """Verify environment variables load cleanly from `.env`."""
    config = load_config()

    assert isinstance(config, dict), "Config should be returned as a dictionary."
    assert config["api_base_url"] == "https://api.frankfurter.dev/v1"
    assert config["base_currency"] == "INR"
    assert config["request_timeout"] == 10


def test_target_currencies_list():
    """Verify TARGETS becomes a clean list of six currency codes."""
    config = load_config()
    targets = config["targets"]

    assert isinstance(targets, list), "targets must be a Python list."
    assert len(targets) == 6, f"Expected 6 target currencies, got {len(targets)}."
    assert targets == ["USD", "EUR", "GBP", "JPY", "AUD", "SGD"]

    # Check helper parsing with extra spaces, lowercase, and empty items
    parsed = parse_targets(" usd, eur , , usd ")
    assert parsed == ["USD", "EUR"]


def test_use_cache_boolean():
    """Verify USE_CACHE is converted strictly into a Python Boolean."""
    config = load_config()

    assert type(config["use_cache"]) is bool, "use_cache must be a bool."
    assert config["use_cache"] is True

    assert parse_bool("true") is True
    assert parse_bool("FALSE") is False

    invalid_bool_caught = False
    try:
        parse_bool("maybe")
    except ValueError:
        invalid_bool_caught = True
    assert invalid_bool_caught, "Invalid Boolean string should raise ValueError."


def test_dates_are_valid():
    """Verify start_date is 2021-01-01, end_date is today, and date validation works."""
    config = load_config()

    assert isinstance(config["start_date"], date)
    assert isinstance(config["end_date"], date)
    assert config["start_date"] == date(2021, 1, 1)
    assert config["end_date"] == date.today()
    assert config["start_date"] <= config["end_date"]

    # Check invalid date format raises ValueError
    invalid_date_caught = False
    try:
        parse_date("2021-13-45")
    except ValueError:
        invalid_date_caught = True
    assert invalid_date_caught, "Invalid date format should raise ValueError."

    # Check start_date > end_date raises ValueError
    bad_range_config = dict(config)
    bad_range_config["start_date"] = date(2099, 1, 1)
    bad_range_caught = False
    try:
        validate_config(bad_range_config)
    except ValueError:
        bad_range_caught = True
    assert bad_range_caught, "start_date after end_date should raise ValueError."


def test_custom_exceptions_import_and_raise():
    """Verify custom exceptions exist, inherit from Exception, and can be raised."""
    assert issubclass(UnknownCurrencyError, Exception)
    assert issubclass(APIExtractionError, Exception)
    assert issubclass(DataValidationError, Exception)

    for exc_class in (UnknownCurrencyError, APIExtractionError, DataValidationError):
        raised = False
        try:
            raise exc_class("test error message")
        except exc_class as error:
            raised = True
            assert str(error) == "test error message"
        assert raised


# ---------------------------------------------------------------------------
# Milestone 3, Part 2 Tests: Currency Validation and API Extraction
# ---------------------------------------------------------------------------


class FakeResponse:
    """Simple fake HTTP response object for testing without live API calls."""

    def __init__(self, status_code, payload=None, headers=None, text="", json_error=False):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}
        self.text = text
        self._json_error = json_error

    def json(self):
        if self._json_error:
            raise ValueError("Invalid JSON")
        return self._payload


def _make_test_config(raw_data_dir, targets=None, use_cache=True):
    """Build a test config dictionary without hardcoding live paths."""
    return {
        "api_base_url": "https://api.frankfurter.dev/v1",
        "base_currency": "INR",
        "targets": targets if targets is not None else ["USD", "EUR", "GBP", "JPY", "AUD", "SGD"],
        "use_cache": use_cache,
        "start_date": date(2021, 1, 1),
        "end_date": date(2022, 6, 30),
        "request_timeout": 10,
        "raw_data_dir": raw_data_dir,
    }


def test_year_windows_full_and_partial():
    """Verify year_windows splits multi-year and partial-year ranges accurately."""
    windows = year_windows(date(2021, 1, 1), date(2023, 6, 30))
    assert windows == [
        (date(2021, 1, 1), date(2021, 12, 31)),
        (date(2022, 1, 1), date(2022, 12, 31)),
        (date(2023, 1, 1), date(2023, 6, 30)),
    ]

    # Partial first and partial last year
    partial_both = year_windows(date(2021, 3, 15), date(2022, 8, 10))
    assert partial_both == [
        (date(2021, 3, 15), date(2021, 12, 31)),
        (date(2022, 1, 1), date(2022, 8, 10)),
    ]

    # Single partial year
    single_year = year_windows(date(2024, 5, 1), date(2024, 5, 20))
    assert single_year == [(date(2024, 5, 1), date(2024, 5, 20))]

    # Invalid reversed dates raise ValueError
    invalid_caught = False
    try:
        year_windows(date(2024, 1, 2), date(2024, 1, 1))
    except ValueError:
        invalid_caught = True
    assert invalid_caught


def test_currency_validation_success_and_unknown_error():
    """Verify valid targets pass and unsupported currencies raise UnknownCurrencyError early."""
    sample_catalog = {
        "INR": "Indian Rupee",
        "USD": "United States Dollar",
        "EUR": "Euro",
        "GBP": "British Pound",
        "JPY": "Japanese Yen",
        "AUD": "Australian Dollar",
        "SGD": "Singapore Dollar",
    }

    assert validate_currencies(
        ["USD", "EUR", "GBP", "JPY", "AUD", "SGD"],
        sample_catalog,
        base_currency="INR",
    ) is True

    # Unsupported code raises UnknownCurrencyError mentioning the bad code
    error_caught = False
    try:
        validate_currencies(["USD", "AED", "XYZ"], sample_catalog, base_currency="INR")
    except UnknownCurrencyError as error:
        error_caught = True
        message = str(error)
        assert "AED" in message and "XYZ" in message
    assert error_caught

    # Confirm extract_historical_rates stops BEFORE any historical time-series API call
    with tempfile.TemporaryDirectory() as tmp_dir:
        config = _make_test_config(tmp_dir, targets=["USD", "XYZ"], use_cache=True)
        requested_urls = []

        def fake_get(url, params=None, timeout=10):
            requested_urls.append(url)
            if url.endswith("/currencies"):
                return FakeResponse(200, sample_catalog)
            raise AssertionError("Historical time-series endpoint must not be called!")

        stopped_early = False
        try:
            extract_historical_rates(config, request_func=fake_get, polite_delay=0)
        except UnknownCurrencyError as error:
            stopped_early = True
            assert "XYZ" in str(error)

        assert stopped_early
        assert requested_urls == ["https://api.frankfurter.dev/v1/currencies"]


def test_historical_response_parsing_and_missing_cache_fetch():
    """Verify missing cache fetches from API with params/timeout, parses nested JSON, and caches it."""
    sample_catalog = {
        "INR": "Indian Rupee",
        "USD": "United States Dollar",
        "EUR": "Euro",
        "GBP": "British Pound",
        "JPY": "Japanese Yen",
        "AUD": "Australian Dollar",
        "SGD": "Singapore Dollar",
    }
    sample_2021 = {
        "amount": 1.0,
        "base": "INR",
        "start_date": "2021-01-04",
        "end_date": "2021-12-31",
        "rates": {"2021-01-04": {"USD": 0.01368, "AUD": 0.01775}},
    }
    sample_2022 = {
        "amount": 1.0,
        "base": "INR",
        "start_date": "2022-01-03",
        "end_date": "2022-06-30",
        "rates": {"2022-01-03": {"USD": 0.01345, "AUD": 0.01855}},
    }

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = _make_test_config(tmp_dir, use_cache=True)
        calls = []

        def fake_get(url, params=None, timeout=10):
            calls.append((url, params, timeout))
            if url.endswith("/currencies"):
                return FakeResponse(200, sample_catalog)
            if "2021-01-01..2021-12-31" in url:
                return FakeResponse(200, sample_2021)
            if "2022-01-01..2022-06-30" in url:
                return FakeResponse(200, sample_2022)
            return FakeResponse(404, {"message": "not found"})

        results = extract_historical_rates(config, request_func=fake_get, polite_delay=0)

        # Verify 3 API calls (catalog + 2 years) using params= and timeout=
        assert len(calls) == 3
        assert calls[1][1] == {"base": "INR", "symbols": "USD,EUR,GBP,JPY,AUD,SGD"}
        assert calls[1][2] == 10

        # Verify raw nested JSON structure is preserved (not flattened)
        assert len(results) == 2
        assert results[0]["rates"]["2021-01-04"]["AUD"] == 0.01775
        assert results[1]["rates"]["2022-01-03"]["USD"] == 0.01345

        # Verify cache files were saved to disk
        assert os.path.exists(get_currencies_cache_path(tmp_dir))
        assert os.path.exists(
            get_year_cache_path(tmp_dir, "INR", date(2021, 1, 1), date(2021, 12, 31))
        )
        assert os.path.exists(
            get_year_cache_path(tmp_dir, "INR", date(2022, 1, 1), date(2022, 6, 30))
        )


def test_cache_used_without_api_requests():
    """Verify extraction completes with zero API requests when all cache files exist."""
    sample_catalog = {
        "INR": "Indian Rupee",
        "USD": "United States Dollar",
        "EUR": "Euro",
        "GBP": "British Pound",
        "JPY": "Japanese Yen",
        "AUD": "Australian Dollar",
        "SGD": "Singapore Dollar",
    }
    cached_2021 = {
        "amount": 1.0,
        "base": "INR",
        "start_date": "2021-01-04",
        "end_date": "2021-12-31",
        "rates": {"2021-01-04": {"USD": 0.01368}},
    }

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = _make_test_config(tmp_dir, use_cache=True)
        config["end_date"] = date(2021, 12, 31)

        with open(get_currencies_cache_path(tmp_dir), "w", encoding="utf-8") as f:
            json.dump(sample_catalog, f)
        year_cache = get_year_cache_path(tmp_dir, "INR", date(2021, 1, 1), date(2021, 12, 31))
        with open(year_cache, "w", encoding="utf-8") as f:
            json.dump(cached_2021, f)

        api_call_count = 0

        def fail_if_called(url, params=None, timeout=10):
            nonlocal api_call_count
            api_call_count += 1
            raise AssertionError(f"API should not be called when cache exists: {url}")

        results = extract_historical_rates(config, request_func=fail_if_called, polite_delay=0)
        assert api_call_count == 0
        assert len(results) == 1
        assert results[0]["rates"]["2021-01-04"]["USD"] == 0.01368


def test_failed_api_requests_and_retries():
    """Verify retries (2, 4, 8s), HTTP 429 Retry-After, and APIExtractionError on failure."""
    sleep_calls = []
    original_sleep = time.sleep
    time.sleep = lambda seconds: sleep_calls.append(seconds)

    try:
        # 1. Transient RequestException exhausts retries (2, 4, 8s) and raises APIExtractionError
        sleep_calls.clear()

        def always_network_error(url, params=None, timeout=10):
            raise requests.exceptions.ConnectionError("connection dropped")

        failed_network = False
        try:
            fetch_with_retry(
                "https://api.frankfurter.dev/v1/currencies",
                polite_delay=0,
                request_func=always_network_error,
            )
        except APIExtractionError:
            failed_network = True

        assert failed_network
        assert sleep_calls == [2, 4, 8]

        # 2. HTTP 429 respects Retry-After header, then succeeds on next attempt
        sleep_calls.clear()
        attempts = 0

        def rate_limit_then_ok(url, params=None, timeout=10):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return FakeResponse(429, headers={"Retry-After": "3"})
            return FakeResponse(200, {"USD": "United States Dollar"})

        data = fetch_with_retry(
            "https://api.frankfurter.dev/v1/currencies",
            polite_delay=0,
            request_func=rate_limit_then_ok,
        )
        assert data == {"USD": "United States Dollar"}
        assert sleep_calls == [3.0]

        # 3. Non-retryable HTTP 404 raises APIExtractionError immediately without sleeping
        sleep_calls.clear()

        def not_found(url, params=None, timeout=10):
            return FakeResponse(404, {"message": "not found"})

        failed_404 = False
        try:
            fetch_with_retry(
                "https://api.frankfurter.dev/v1/latest",
                polite_delay=0,
                request_func=not_found,
            )
        except APIExtractionError as error:
            failed_404 = True
            assert "404" in str(error)

        assert failed_404
        assert sleep_calls == []

        # 4. HTTP 500 retries using 2, 4, 8s delays and raises APIExtractionError when exhausted
        sleep_calls.clear()

        def always_500(url, params=None, timeout=10):
            return FakeResponse(500, text="Internal Server Error")

        failed_500 = False
        try:
            fetch_with_retry(
                "https://api.frankfurter.dev/v1/currencies",
                polite_delay=0,
                request_func=always_500,
            )
        except APIExtractionError as error:
            failed_500 = True
            assert "500" in str(error)

        assert failed_500
        assert sleep_calls == [2, 4, 8]

        # 5. Malformed JSON returned by API raises APIExtractionError
        def bad_json_response(url, params=None, timeout=10):
            return FakeResponse(200, json_error=True)

        failed_bad_json = False
        try:
            fetch_with_retry(
                "https://api.frankfurter.dev/v1/currencies",
                polite_delay=0,
                request_func=bad_json_response,
            )
        except APIExtractionError:
            failed_bad_json = True
        assert failed_bad_json

        # 6. Retry-After supports HTTP-date format and falls back when invalid/past
        future_http_date = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=5))
        parsed_future = _parse_retry_after(future_http_date, fallback_seconds=2)
        assert 1.0 <= parsed_future <= 6.0

        past_http_date = "Wed, 21 Oct 2015 07:28:00 GMT"
        assert _parse_retry_after(past_http_date, fallback_seconds=4) == 4
        assert _parse_retry_after("not-a-valid-header", fallback_seconds=8) == 8
    finally:
        time.sleep = original_sleep


def test_invalid_currency_catalog_and_historical_payloads():
    """Verify malformed currency catalogs and invalid historical nested structures raise APIExtractionError."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        config = _make_test_config(tmp_dir, use_cache=True)

        # 1. Invalid currency catalog from API (empty currency name)
        def bad_api_catalog(url, params=None, timeout=10):
            return FakeResponse(200, {"USD": ""})

        bad_api_cat_caught = False
        try:
            fetch_currency_catalog(config, request_func=bad_api_catalog, polite_delay=0)
        except APIExtractionError:
            bad_api_cat_caught = True
        assert bad_api_cat_caught

        # 2. Invalid currency catalog from cache (non-string name)
        catalog_path = get_currencies_cache_path(tmp_dir)
        with open(catalog_path, "w", encoding="utf-8") as f:
            json.dump({"USD": 123}, f)

        bad_cache_cat_caught = False
        try:
            fetch_currency_catalog(config, polite_delay=0)
        except APIExtractionError:
            bad_cache_cat_caught = True
        assert bad_cache_cat_caught

        # 3. Invalid historical nested payloads from API
        bad_historical_payloads = [
            {"base": "", "rates": {"2021-01-04": {"USD": 0.0136}}},
            {"base": "INR", "rates": {"2021-99-99": {"USD": 0.0136}}},
            {"base": "INR", "rates": {"2021-01-04": ["not-a-dict"]}},
            {"base": "INR", "rates": {"2021-01-04": {"": 0.0136}}},
            {"base": "INR", "rates": {"2021-01-04": {"USD": -0.5}}},
            {"base": "INR", "rates": {"2021-01-04": {"USD": True}}},
            {"base": "INR", "rates": {"2021-01-04": {"USD": "0.0136"}}},
        ]

        for bad_payload in bad_historical_payloads:
            def bad_api_history(url, params=None, timeout=10, payload=bad_payload):
                return FakeResponse(200, payload)

            bad_hist_caught = False
            try:
                fetch_historical_year(
                    config,
                    date(2021, 1, 1),
                    date(2021, 12, 31),
                    request_func=bad_api_history,
                    polite_delay=0,
                )
            except APIExtractionError:
                bad_hist_caught = True
            assert bad_hist_caught, f"Expected APIExtractionError for payload: {bad_payload}"


def test_use_cache_false_bypasses_existing_cache():
    """Verify USE_CACHE=False makes API requests even when valid cache files already exist."""
    cached_catalog = {
        "INR": "Indian Rupee",
        "USD": "United States Dollar",
        "EUR": "Euro",
        "GBP": "British Pound",
        "JPY": "Japanese Yen",
        "AUD": "Australian Dollar",
        "SGD": "Singapore Dollar",
    }
    cached_2021 = {
        "amount": 1.0,
        "base": "INR",
        "rates": {"2021-01-04": {"USD": 0.01111}},
    }
    fresh_2021 = {
        "amount": 1.0,
        "base": "INR",
        "rates": {"2021-01-04": {"USD": 0.01368}},
    }

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = _make_test_config(tmp_dir, use_cache=False)
        config["end_date"] = date(2021, 12, 31)

        # Pre-populate valid cache files on disk
        with open(get_currencies_cache_path(tmp_dir), "w", encoding="utf-8") as f:
            json.dump(cached_catalog, f)
        year_path = get_year_cache_path(tmp_dir, "INR", date(2021, 1, 1), date(2021, 12, 31))
        with open(year_path, "w", encoding="utf-8") as f:
            json.dump(cached_2021, f)

        api_calls = []

        def fake_get(url, params=None, timeout=10):
            api_calls.append(url)
            if url.endswith("/currencies"):
                return FakeResponse(200, cached_catalog)
            return FakeResponse(200, fresh_2021)

        results = extract_historical_rates(config, request_func=fake_get, polite_delay=0)

        assert len(api_calls) == 2
        assert results[0]["rates"]["2021-01-04"]["USD"] == 0.01368


def test_corrupted_and_malformed_cache_handling():
    """Verify corrupted or structurally invalid cache files raise APIExtractionError."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        # 1. Broken JSON syntax in currency catalog cache
        catalog_path = get_currencies_cache_path(tmp_dir)
        with open(catalog_path, "w", encoding="utf-8") as f:
            f.write("{broken json")

        corrupt_catalog_caught = False
        try:
            read_json_cache(catalog_path)
        except APIExtractionError:
            corrupt_catalog_caught = True
        assert corrupt_catalog_caught

        # 2. Empty JSON object in cache is rejected
        with open(catalog_path, "w", encoding="utf-8") as f:
            f.write("{}")

        config = _make_test_config(tmp_dir, use_cache=True)
        empty_catalog_caught = False
        try:
            fetch_currency_catalog(config, polite_delay=0)
        except APIExtractionError:
            empty_catalog_caught = True
        assert empty_catalog_caught

        # 3. Historical cache file missing 'rates' key is rejected
        year_path = get_year_cache_path(tmp_dir, "INR", date(2021, 1, 1), date(2021, 12, 31))
        with open(year_path, "w", encoding="utf-8") as f:
            json.dump({"base": "INR"}, f)

        missing_rates_caught = False
        try:
            fetch_historical_year(config, date(2021, 1, 1), date(2021, 12, 31), polite_delay=0)
        except APIExtractionError:
            missing_rates_caught = True
        assert missing_rates_caught


def run_all_tests():
    """Run all Part 1 and Part 2 plain-assert tests."""
    # Part 1 tests
    test_load_config_from_env()
    test_target_currencies_list()
    test_use_cache_boolean()
    test_dates_are_valid()
    test_custom_exceptions_import_and_raise()

    # Part 2 tests
    test_year_windows_full_and_partial()
    test_currency_validation_success_and_unknown_error()
    test_historical_response_parsing_and_missing_cache_fetch()
    test_cache_used_without_api_requests()
    test_failed_api_requests_and_retries()
    test_corrupted_and_malformed_cache_handling()
    test_invalid_currency_catalog_and_historical_payloads()
    test_use_cache_false_bypasses_existing_cache()

    print("All Milestone 3 Part 1 & Part 2 checks passed successfully!")


if __name__ == "__main__":
    run_all_tests()
