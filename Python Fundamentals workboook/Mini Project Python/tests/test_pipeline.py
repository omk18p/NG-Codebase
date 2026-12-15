"""
Tests for Milestone 3 (Parts 1–7): Configuration, Extraction, Transformation, Models, Loaders, Pipeline, and Reporting.

Uses plain `assert` statements and runs directly with:
    python tests/test_pipeline.py
"""

import copy
import csv
import json
import math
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
from src.loaders import (
    PROCESSED_COLUMNS,
    prepare_processed_records,
    save_outputs,
    save_processed_csv,
    save_processed_json,
    save_rejected_records,
)
from src.models import ExchangeRate
from src.pipeline import (
    BaseExtractor,
    BaseLoader,
    BaseTransformer,
    ChainedTransformer,
    DataPipeline,
    ExchangeRateLoader,
    ExchangeRateTransformer,
    FrankfurterExtractor,
    _count_valid_and_filled,
)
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
from src.transformers import (
    calculate_percentage_change,
    classify_daily_movements,
    classify_movement,
    deduplicate_records,
    fill_missing_dates,
    filter_by_date_range,
    flatten_api_responses,
    flatten_api_responses_with_rejections,
    flatten_payload,
    sort_records,
    transform_exchange_rates,
    transform_exchange_rates_with_rejections,
    validate_records,
    validate_records_with_rejections,
)
from src.report import (
    analyze_best_usd_conversion,
    analyze_big_moves_per_year,
    analyze_gap_filling,
    analyze_inr_movement,
    analyze_usd_jpy_cross_rate,
    analyze_volatility,
    fetch_direct_usd_jpy_rate,
    generate_report,
    run_all_analyses,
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

    original_use_cache = os.environ.get("USE_CACHE")
    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            for raw_flag, expected_bool in (("true", True), ("false", False)):
                temp_env_path = os.path.join(tmp_dir, f".env.{raw_flag}")
                with open(temp_env_path, "w", encoding="utf-8") as env_file:
                    env_file.write(
                        "API_BASE_URL=https://api.frankfurter.dev/v1\n"
                        "BASE_CURRENCY=INR\n"
                        "TARGETS=USD,EUR,GBP,JPY,AUD,SGD\n"
                        "START_DATE=2021-01-01\n"
                        f"USE_CACHE={raw_flag}\n"
                        "REQUEST_TIMEOUT=10\n"
                    )
                os.environ.pop("USE_CACHE", None)
                loaded = load_config(env_path=temp_env_path)
                assert loaded["use_cache"] is expected_bool
    finally:
        if original_use_cache is None:
            os.environ.pop("USE_CACHE", None)
        else:
            os.environ["USE_CACHE"] = original_use_cache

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


# ---------------------------------------------------------------------------
# Milestone 3, Part 3 Tests: Data Transformation
# ---------------------------------------------------------------------------


def test_flatten_nested_api_responses_and_preserve_raw():
    """Verify nested JSON flattens to expected fields without modifying raw payloads."""
    raw_payload = {
        "base": "INR",
        "rates": {
            "2021-01-04": {"USD": 0.0136, "EUR": 0.0111},
            "2021-01-05": {"USD": 0.0137, "EUR": 0.0112},
        },
    }
    raw_snapshot = copy.deepcopy(raw_payload)

    records = flatten_api_responses([raw_payload])

    assert raw_payload == raw_snapshot, "Original raw payload must remain unchanged."
    assert len(records) == 4

    usd_jan4 = [
        r for r in records if r["date"] == date(2021, 1, 4) and r["target_currency"] == "USD"
    ][0]
    assert isinstance(usd_jan4["date"], date)
    assert usd_jan4["base_currency"] == "INR"
    assert usd_jan4["target_currency"] == "USD"
    assert usd_jan4["rate"] == 0.0136


def test_filter_date_range_start_and_end():
    """Verify records before start_date and after end_date are excluded."""
    records = [
        {"date": date(2020, 12, 31), "base_currency": "INR", "target_currency": "USD", "rate": 0.0135},
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "USD", "rate": 0.0136},
        {"date": date(2021, 1, 5), "base_currency": "INR", "target_currency": "USD", "rate": 0.0137},
        {"date": date(2021, 1, 6), "base_currency": "INR", "target_currency": "USD", "rate": 0.0138},
    ]

    filtered = filter_by_date_range(records, date(2021, 1, 1), date(2021, 1, 5))
    kept_dates = [r["date"] for r in filtered]
    assert kept_dates == [date(2021, 1, 1), date(2021, 1, 5)]


def test_validate_records_invalid_dates_currencies_and_rates():
    """Verify invalid dates, invalid currencies, and invalid rates raise DataValidationError."""
    # 1. Invalid date in raw payload
    bad_date_caught = False
    try:
        flatten_payload({"base": "INR", "rates": {"2021-13-45": {"USD": 0.0136}}})
    except DataValidationError:
        bad_date_caught = True
    assert bad_date_caught

    # 2. Invalid base currency and unknown target currency
    for bad_record in (
        {"date": date(2021, 1, 4), "base_currency": "USD", "target_currency": "EUR", "rate": 0.8},
        {"date": date(2021, 1, 4), "base_currency": "INR", "target_currency": "XYZ", "rate": 0.01},
    ):
        bad_curr_caught = False
        try:
            validate_records([bad_record], "INR", ["USD", "EUR"])
        except DataValidationError:
            bad_curr_caught = True
        assert bad_curr_caught

    # 3. Zero, negative, Boolean, string, NaN, and infinite rates
    bad_rates = [0, 0.0, -0.0136, True, False, "0.0136", math.nan, math.inf, -math.inf, None]
    for bad_rate in bad_rates:
        bad_rate_record = {
            "date": date(2021, 1, 4),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": bad_rate,
        }
        bad_rate_caught = False
        try:
            validate_records([bad_rate_record], "INR", ["USD"])
        except DataValidationError:
            bad_rate_caught = True
        assert bad_rate_caught, f"Expected DataValidationError for rate={bad_rate!r}"


def test_duplicate_identical_and_conflicting_records():
    """Verify identical duplicates are ignored and conflicting duplicates raise DataValidationError."""
    identical = [
        {"date": date(2021, 1, 4), "base_currency": "INR", "target_currency": "USD", "rate": 0.0136},
        {"date": date(2021, 1, 4), "base_currency": "INR", "target_currency": "USD", "rate": 0.0136},
    ]
    deduped = deduplicate_records(identical)
    assert len(deduped) == 1
    assert deduped[0]["rate"] == 0.0136

    conflicting = [
        {"date": date(2021, 1, 4), "base_currency": "INR", "target_currency": "USD", "rate": 0.0136},
        {"date": date(2021, 1, 4), "base_currency": "INR", "target_currency": "USD", "rate": 0.0140},
    ]
    conflict_caught = False
    try:
        deduplicate_records(conflicting)
    except DataValidationError:
        conflict_caught = True
    assert conflict_caught


def test_gap_filling_weekends_holidays_and_leading_unavailable():
    """Verify forward-filling after real observations and unavailable leading missing dates."""
    # USD starts on 2021-01-01 (no leading gap), misses Sat/Sun (Jan 2-3), resumes Jan 4
    # EUR has no rate until 2021-01-04 (so Jan 1, 2, 3 are leading missing dates)
    records = [
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "USD", "rate": 0.0136},
        {"date": date(2021, 1, 4), "base_currency": "INR", "target_currency": "USD", "rate": 0.0137},
        {"date": date(2021, 1, 4), "base_currency": "INR", "target_currency": "EUR", "rate": 0.0111},
        {"date": date(2021, 1, 6), "base_currency": "INR", "target_currency": "EUR", "rate": 0.0112},
    ]

    filled = fill_missing_dates(
        records,
        base_currency="INR",
        targets=["USD", "EUR"],
        start_date=date(2021, 1, 1),
        end_date=date(2021, 1, 6),
    )
    enriched = classify_daily_movements(filled)

    by_key = {(r["target_currency"], r["date"]): r for r in enriched}

    # USD Jan 2 & 3 forward-filled from Jan 1 with pct_change=None and classification="Filled"
    for missing_day in (date(2021, 1, 2), date(2021, 1, 3)):
        row = by_key[("USD", missing_day)]
        assert row["rate"] == 0.0136
        assert row["is_filled"] is True
        assert row["is_available"] is True
        assert row["pct_change"] is None
        assert row["classification"] == "Filled"
        assert row["classification"] not in ("Big Move", "Notable", "Stable")

    # EUR Jan 1, 2, 3 are leading missing dates -> rate=None, is_filled=False, is_available=False, Unavailable
    for leading_day in (date(2021, 1, 1), date(2021, 1, 2), date(2021, 1, 3)):
        row = by_key[("EUR", leading_day)]
        assert row["rate"] is None
        assert row["is_filled"] is False
        assert row["is_available"] is False
        assert row["pct_change"] is None
        assert row["classification"] == "Unavailable"
        assert row["classification"] not in ("Big Move", "Notable", "Stable")

    # EUR Jan 4 is first real observation -> No History; Jan 5 is Filled; Jan 6 compares to Jan 4
    assert by_key[("EUR", date(2021, 1, 4))]["classification"] == "No History"
    assert by_key[("EUR", date(2021, 1, 4))]["pct_change"] is None
    assert by_key[("EUR", date(2021, 1, 5))]["classification"] == "Filled"
    assert by_key[("EUR", date(2021, 1, 5))]["rate"] == 0.0111
    assert by_key[("EUR", date(2021, 1, 5))]["pct_change"] is None

    expected_eur_jan6_pct = ((0.0112 - 0.0111) / 0.0111) * 100
    assert abs(by_key[("EUR", date(2021, 1, 6))]["pct_change"] - expected_eur_jan6_pct) < 1e-9


def test_percentage_change_boundaries_and_real_observation_comparison():
    """Verify exact 0.5% / 1.0% boundaries and comparison against previous REAL rate."""
    assert abs(calculate_percentage_change(201.0, 200.0) - 0.5) < 1e-9
    assert abs(calculate_percentage_change(198.0, 200.0) - (-1.0)) < 1e-9

    unsorted_sample = [
        {"date": date(2021, 1, 2), "target_currency": "USD"},
        {"date": date(2021, 1, 1), "target_currency": "USD"},
        {"date": date(2021, 1, 1), "target_currency": "AUD"},
    ]
    assert [(r["date"], r["target_currency"]) for r in sort_records(unsorted_sample)] == [
        (date(2021, 1, 1), "AUD"),
        (date(2021, 1, 1), "USD"),
        (date(2021, 1, 2), "USD"),
    ]

    # Exact boundary checks on classify_movement
    assert classify_movement(None, is_filled=False, is_available=True) == "No History"
    assert classify_movement(0.4999, is_filled=False, is_available=True) == "Stable"
    assert classify_movement(-0.4999, is_filled=False, is_available=True) == "Stable"
    assert classify_movement(0.5, is_filled=False, is_available=True) == "Notable"
    assert classify_movement(-0.5, is_filled=False, is_available=True) == "Notable"
    assert classify_movement(0.9999, is_filled=False, is_available=True) == "Notable"
    assert classify_movement(1.0, is_filled=False, is_available=True) == "Big Move"
    assert classify_movement(-1.0, is_filled=False, is_available=True) == "Big Move"
    assert classify_movement(0.0, is_filled=True, is_available=True) == "Filled"
    assert classify_movement(None, is_filled=False, is_available=False) == "Unavailable"

    # Floating-point tolerance checks: slightly below 0.5% and 1.0% within 1e-9
    assert classify_movement(0.5 - 5e-10, is_filled=False, is_available=True) == "Notable"
    assert classify_movement(-(0.5 - 5e-10), is_filled=False, is_available=True) == "Notable"
    assert classify_movement(1.0 - 5e-10, is_filled=False, is_available=True) == "Big Move"
    assert classify_movement(-(1.0 - 5e-10), is_filled=False, is_available=True) == "Big Move"
    # Outside tolerance still stays in the lower category
    assert classify_movement(0.5 - 1e-6, is_filled=False, is_available=True) == "Stable"
    assert classify_movement(1.0 - 1e-6, is_filled=False, is_available=True) == "Notable"
    # IEEE-754 float expression ((1.005 - 1.000) / 1.000) * 100 -> 0.49999999999998934 -> Notable
    float_half_pct = calculate_percentage_change(1.005, 1.000)
    assert classify_movement(float_half_pct, is_filled=False, is_available=True) == "Notable"

    # End-to-end transformation with filled gap + exact boundaries + sorting
    raw_payloads = [
        {
            "base": "INR",
            "rates": {
                # Out-of-range before start_date (should be excluded)
                "2020-12-31": {"USD": 199.0, "AUD": 200.0},
                # Day 1 real: No History
                "2021-01-01": {"USD": 200.0, "AUD": 200.0},
                # Day 2 (2021-01-02) missing -> Filled
                # Day 3 real: USD +0.5% exact (Notable), AUD -1.0% exact (Big Move)
                "2021-01-03": {"USD": 201.0, "AUD": 198.0},
                # Day 4 real: USD ~+0.2% (Stable), AUD +1.01% (Big Move)
                "2021-01-04": {"USD": 201.402, "AUD": 200.0},
                # Out-of-range after end_date (should be excluded)
                "2021-01-05": {"USD": 210.0, "AUD": 210.0},
            },
        }
    ]
    config = {
        "base_currency": "INR",
        "targets": ["USD", "AUD"],
        "start_date": date(2021, 1, 1),
        "end_date": date(2021, 1, 4),
    }

    transformed = transform_exchange_rates(raw_payloads, config)

    # 4 calendar days x 2 currencies = 8 records
    assert len(transformed) == 8

    # Verify exact sorting: date ascending, then target_currency ascending ("AUD" before "USD")
    expected_order = [
        (date(2021, 1, 1), "AUD"),
        (date(2021, 1, 1), "USD"),
        (date(2021, 1, 2), "AUD"),
        (date(2021, 1, 2), "USD"),
        (date(2021, 1, 3), "AUD"),
        (date(2021, 1, 3), "USD"),
        (date(2021, 1, 4), "AUD"),
        (date(2021, 1, 4), "USD"),
    ]
    actual_order = [(r["date"], r["target_currency"]) for r in transformed]
    assert actual_order == expected_order

    by_key = {(r["date"], r["target_currency"]): r for r in transformed}
    assert by_key[(date(2021, 1, 1), "USD")]["classification"] == "No History"
    assert by_key[(date(2021, 1, 2), "USD")]["classification"] == "Filled"
    assert by_key[(date(2021, 1, 2), "USD")]["pct_change"] is None
    assert by_key[(date(2021, 1, 3), "USD")]["classification"] == "Notable"
    assert abs(by_key[(date(2021, 1, 3), "USD")]["pct_change"] - 0.5) < 1e-9
    assert by_key[(date(2021, 1, 3), "AUD")]["classification"] == "Big Move"
    assert abs(by_key[(date(2021, 1, 3), "AUD")]["pct_change"] - (-1.0)) < 1e-9
    assert by_key[(date(2021, 1, 4), "USD")]["classification"] == "Stable"
    assert by_key[(date(2021, 1, 4), "AUD")]["classification"] == "Big Move"


# ---------------------------------------------------------------------------
# Milestone 3, Part 4 Tests: ExchangeRate Domain Model
# ---------------------------------------------------------------------------


def test_exchange_rate_creation_and_invalid_inputs():
    """Verify valid ExchangeRate creation and rejection of invalid dates/currencies."""
    rate_from_date = ExchangeRate(date(2024, 1, 10), "usd", 0.012)
    assert rate_from_date.date == date(2024, 1, 10)
    assert rate_from_date.currency == "USD"
    assert rate_from_date.rate == 0.012

    rate_from_str = ExchangeRate("2024-01-10", "EUR", 0.011)
    assert rate_from_str.date == date(2024, 1, 10)
    assert rate_from_str.currency == "EUR"

    # Invalid dates raise ValueError
    for bad_date in (None, "", "2024-13-45", "10-01-2024", 20240110, datetime.now()):
        caught = False
        try:
            ExchangeRate(bad_date, "USD", 0.012)
        except ValueError:
            caught = True
        assert caught, f"Expected ValueError for invalid date {bad_date!r}"

    # Invalid currencies raise ValueError
    for bad_currency in ("", "   ", None, 123):
        caught = False
        try:
            ExchangeRate(date(2024, 1, 10), bad_currency, 0.012)
        except ValueError:
            caught = True
        assert caught, f"Expected ValueError for invalid currency {bad_currency!r}"


def test_exchange_rate_property_setter_and_inverse():
    """Verify @property rate validation, setter updates, and inverse calculation."""
    # Invalid rates rejected on creation (including unrepresentably large integers)
    invalid_rates = [0, 0.0, -0.012, True, False, "0.012", math.nan, math.inf, -math.inf, None, 10**1000]
    for bad_rate in invalid_rates:
        caught = False
        try:
            ExchangeRate(date(2024, 1, 10), "USD", bad_rate)
        except ValueError:
            caught = True
        assert caught, f"Expected ValueError for rate {bad_rate!r}"

    # Valid setter update and inverse calculation
    fx = ExchangeRate(date(2024, 1, 10), "USD", 0.012)
    assert abs(fx.inverse - (1.0 / 0.012)) < 1e-9

    fx.rate = 0.0125
    assert fx.rate == 0.0125
    assert abs(fx.inverse - 80.0) < 1e-9

    # Invalid setter update raises ValueError and preserves existing rate
    setter_caught = False
    try:
        fx.rate = -1.0
    except ValueError:
        setter_caught = True
    assert setter_caught
    assert fx.rate == 0.0125


def test_exchange_rate_equality_and_repr():
    """Verify __eq__ across matching/differing fields and unrelated types, plus __repr__."""
    base_fx = ExchangeRate(date(2024, 1, 10), "USD", 0.012)
    same_fx = ExchangeRate("2024-01-10", "usd", 0.012)
    diff_date = ExchangeRate(date(2024, 1, 11), "USD", 0.012)
    diff_currency = ExchangeRate(date(2024, 1, 10), "EUR", 0.012)
    diff_rate = ExchangeRate(date(2024, 1, 10), "USD", 0.013)

    assert base_fx == same_fx
    assert base_fx != diff_date
    assert base_fx != diff_currency
    assert base_fx != diff_rate
    assert (base_fx == "ExchangeRate") is False
    assert (base_fx == 0.012) is False

    text = repr(base_fx)
    assert "2024-01-10" in text
    assert "USD" in text
    assert "0.012" in text


def test_exchange_rate_from_api_and_pct_change():
    """Verify from_api() construction and pct_change() calculations and validation."""
    from_api_fx = ExchangeRate.from_api("2024-01-10", "JPY", 1.75)
    assert isinstance(from_api_fx, ExchangeRate)
    assert from_api_fx == ExchangeRate(date(2024, 1, 10), "JPY", 1.75)

    # Positive, negative, and zero percentage changes
    assert abs(ExchangeRate.pct_change(200.0, 202.0) - 1.0) < 1e-9
    assert abs(ExchangeRate.pct_change(200.0, 198.0) - (-1.0)) < 1e-9
    assert ExchangeRate.pct_change(1.75, 1.75) == 0.0

    # Invalid inputs rejected with ValueError
    invalid_pairs = [
        (0, 1.0),
        (-1.0, 1.0),
        (1.0, 0),
        (1.0, -0.5),
        (True, 1.0),
        (1.0, False),
        ("1.0", 1.1),
        (math.nan, 1.0),
        (1.0, math.inf),
    ]
    for old_val, new_val in invalid_pairs:
        caught = False
        try:
            ExchangeRate.pct_change(old_val, new_val)
        except ValueError:
            caught = True
        assert caught, f"Expected ValueError for pct_change({old_val!r}, {new_val!r})"


# ---------------------------------------------------------------------------
# Milestone 3, Part 5 Tests: Data Loading and Storage
# ---------------------------------------------------------------------------


def _sample_transformed_records():
    """Build realistic Part 3 transformed records including real, filled, and unavailable rows."""
    return [
        {
            "date": date(2021, 1, 1),
            "base_currency": "INR",
            "target_currency": "EUR",
            "rate": None,
            "is_filled": False,
            "is_available": False,
            "pct_change": None,
            "classification": "Unavailable",
        },
        {
            "date": date(2021, 1, 1),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0125,
            "is_filled": False,
            "is_available": True,
            "pct_change": None,
            "classification": "No History",
        },
        {
            "date": date(2021, 1, 2),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0125,
            "is_filled": True,
            "is_available": True,
            "pct_change": None,
            "classification": "Filled",
        },
        {
            "date": date(2021, 1, 4),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.012625,
            "is_filled": False,
            "is_available": True,
            "pct_change": 1.0,
            "classification": "Big Move",
        },
    ]


def test_save_processed_csv_and_json_contents_dates_and_nones():
    """Verify CSV/JSON creation, schema columns, ISO dates, None serialization, and directory creation."""
    records = _sample_transformed_records()

    with tempfile.TemporaryDirectory() as tmp_dir:
        # Use nested nonexistent subdirectories to verify automatic directory creation
        processed_dir = os.path.join(tmp_dir, "nested", "processed")
        rejected_dir = os.path.join(tmp_dir, "nested", "rejected")
        test_config = {
            "processed_data_dir": processed_dir,
            "rejected_data_dir": rejected_dir,
        }

        summary = save_outputs(records, test_config, rejected_records=[])

        assert os.path.exists(summary["csv_path"])
        assert os.path.exists(summary["json_path"])
        assert os.path.exists(summary["rejected_path"])
        assert summary["processed_count"] == 4
        assert summary["json_count"] == 4
        assert summary["rejected_count"] == 0

        # Verify CSV contents, header order, YYYY-MM-DD dates, and None -> ""
        with open(summary["csv_path"], "r", encoding="utf-8", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            assert tuple(reader.fieldnames) == PROCESSED_COLUMNS
            csv_rows = list(reader)

        assert len(csv_rows) == 4
        # First row is 2021-01-01 EUR (Unavailable)
        assert csv_rows[0]["date"] == "2021-01-01"
        assert csv_rows[0]["target_currency"] == "EUR"
        assert csv_rows[0]["rate"] == ""
        assert csv_rows[0]["inverse_rate"] == ""
        assert csv_rows[0]["pct_change"] == ""
        assert csv_rows[0]["is_filled"] == "False"
        assert csv_rows[0]["is_available"] == "False"
        assert csv_rows[0]["classification"] == "Unavailable"

        # Second row is 2021-01-01 USD (No History)
        assert csv_rows[1]["date"] == "2021-01-01"
        assert csv_rows[1]["target_currency"] == "USD"
        assert abs(float(csv_rows[1]["inverse_rate"]) - 80.0) < 1e-9
        assert csv_rows[1]["pct_change"] == ""

        # Verify JSON contents, indentation, ISO dates, and None -> JSON null
        with open(summary["json_path"], "r", encoding="utf-8") as json_file:
            raw_json_text = json_file.read()
            loaded_json = json.loads(raw_json_text)

        assert "\n  {" in raw_json_text, "JSON should be formatted with indentation."
        assert len(loaded_json) == 4
        assert loaded_json[0]["date"] == "2021-01-01"
        assert loaded_json[0]["rate"] is None
        assert loaded_json[0]["inverse_rate"] is None
        assert loaded_json[0]["pct_change"] is None
        assert loaded_json[3]["date"] == "2021-01-04"
        assert loaded_json[3]["classification"] == "Big Move"


def test_save_rejected_records_separately():
    """Verify rejected records are saved separately with reasons and safe JSON serialization."""
    processed_records = _sample_transformed_records()
    rejected_records = [
        {
            "date": date(2021, 1, 5),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": -0.01,
            "reason": "Rate must be positive",
        },
        {
            "date": "2021-13-45",
            "base_currency": "INR",
            "target_currency": "EUR",
            "rate": math.nan,
            "reason": "Invalid date and NaN rate",
        },
    ]

    with tempfile.TemporaryDirectory() as tmp_dir:
        test_config = {
            "processed_data_dir": os.path.join(tmp_dir, "processed"),
            "rejected_data_dir": os.path.join(tmp_dir, "rejected"),
        }
        summary = save_outputs(processed_records, test_config, rejected_records=rejected_records)

        # Processed and rejected files are strictly separate
        assert os.path.dirname(summary["csv_path"]) != os.path.dirname(summary["rejected_path"])

        with open(summary["json_path"], "r", encoding="utf-8") as f:
            processed_data = json.load(f)
        with open(summary["rejected_path"], "r", encoding="utf-8") as f:
            rejected_data = json.load(f)

        assert len(processed_data) == 4
        assert len(rejected_data) == 2
        assert rejected_data[0]["reason"] == "Rate must be positive"
        assert rejected_data[0]["date"] == "2021-01-05"
        assert rejected_data[1]["reason"] == "Invalid date and NaN rate"
        assert rejected_data[1]["rate"] == "nan"


def test_loader_empty_inputs_and_idempotency():
    """Verify empty inputs and repeated executions without duplicate records."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        empty_csv = os.path.join(tmp_dir, "empty", "rates.csv")
        empty_json = os.path.join(tmp_dir, "empty", "rates.json")
        empty_rejected = os.path.join(tmp_dir, "empty", "rejected.json")

        assert save_processed_csv([], empty_csv) == 0
        assert save_processed_json([], empty_json) == 0
        assert save_rejected_records([], empty_rejected) == 0

        with open(empty_csv, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            assert tuple(reader.fieldnames) == PROCESSED_COLUMNS
            assert list(reader) == []

        with open(empty_json, "r", encoding="utf-8") as f:
            assert json.load(f) == []
        with open(empty_rejected, "r", encoding="utf-8") as f:
            assert json.load(f) == []

        # Repeated runs with identical records + an identical duplicate in input produce no duplicates
        records = _sample_transformed_records()
        records_with_identical_dup = records + [copy.deepcopy(records[1])]

        csv_path = os.path.join(tmp_dir, "processed", "exchange_rates.csv")
        json_path = os.path.join(tmp_dir, "processed", "exchange_rates.json")

        assert save_processed_csv(records_with_identical_dup, csv_path) == 4
        assert save_processed_csv(records, csv_path) == 4
        assert save_processed_json(records_with_identical_dup, json_path) == 4
        assert save_processed_json(records, json_path) == 4

        with open(csv_path, "r", encoding="utf-8", newline="") as f:
            assert len(list(csv.DictReader(f))) == 4
        with open(json_path, "r", encoding="utf-8") as f:
            assert len(json.load(f)) == 4


def test_loader_invalid_inputs_conflicts_and_atomic_write_safety():
    """Verify invalid records, conflicting duplicates, and atomic write protection on failure."""
    records = _sample_transformed_records()

    with tempfile.TemporaryDirectory() as tmp_dir:
        json_path = os.path.join(tmp_dir, "processed", "exchange_rates.json")
        csv_path = os.path.join(tmp_dir, "processed", "exchange_rates.csv")
        rejected_path = os.path.join(tmp_dir, "rejected", "rejected_records.json")

        # Write valid baseline files first
        assert save_processed_json(records, json_path) == 4
        assert save_processed_csv(records, csv_path) == 4

        # 1. Conflicting duplicate for same (date, base_currency, target_currency) raises DataValidationError
        conflicting = records + [
            {
                "date": date(2021, 1, 1),
                "base_currency": "INR",
                "target_currency": "USD",
                "rate": 0.0999,
                "is_filled": False,
                "is_available": True,
                "pct_change": None,
                "classification": "No History",
            }
        ]
        conflict_caught = False
        try:
            save_processed_json(conflicting, json_path)
        except DataValidationError:
            conflict_caught = True
        assert conflict_caught

        # 2. Non-standard JSON values (NaN / Inf) in processed records raise DataValidationError
        nan_record = [
            {
                "date": date(2021, 1, 1),
                "base_currency": "INR",
                "target_currency": "USD",
                "rate": math.nan,
                "is_filled": False,
                "is_available": True,
                "pct_change": None,
                "classification": "No History",
            }
        ]
        nan_caught = False
        try:
            save_processed_json(nan_record, json_path)
        except DataValidationError:
            nan_caught = True
        assert nan_caught

        # 3. Rejected entry missing 'reason' raises DataValidationError
        missing_reason_caught = False
        try:
            save_rejected_records([{"date": "2021-01-01", "rate": -1}], rejected_path)
        except DataValidationError:
            missing_reason_caught = True
        assert missing_reason_caught

        # 4. Simulated write/replace failure cleans up temp file and preserves existing output
        original_replace = os.replace

        def failing_replace(src, dst):
            raise OSError("simulated disk error")

        os.replace = failing_replace
        write_failed = False
        try:
            save_processed_json([], json_path)
        except OSError:
            write_failed = True
        finally:
            os.replace = original_replace
        assert write_failed

        # 5. Atomic write safety: existing valid JSON/CSV files remain untouched after failed writes
        with open(json_path, "r", encoding="utf-8") as f:
            assert len(json.load(f)) == 4
        with open(csv_path, "r", encoding="utf-8", newline="") as f:
            assert len(list(csv.DictReader(f))) == 4

        # Ensure no leftover temporary .tmp_ files remain
        leftover_temps = [
            name for name in os.listdir(os.path.dirname(json_path)) if name.startswith(".tmp_")
        ]
        assert leftover_temps == []


def test_loader_inverse_rate_validation():
    """Verify inverse_rate validation, consistency checks, and automatic calculation."""
    base_row = {
        "date": date(2021, 1, 4),
        "base_currency": "INR",
        "target_currency": "USD",
        "rate": 0.0125,
        "is_filled": False,
        "is_available": True,
        "pct_change": None,
        "classification": "No History",
    }

    # Invalid explicit inverse_rate values (negative, zero, bool, NaN, inf, non-numeric, inconsistent)
    invalid_inverses = [-80.0, 0, 0.0, True, False, math.nan, math.inf, -math.inf, "80.0", 50.0]
    for bad_inverse in invalid_inverses:
        bad_record = dict(base_row)
        bad_record["inverse_rate"] = bad_inverse
        caught = False
        try:
            prepare_processed_records([bad_record])
        except DataValidationError:
            caught = True
        assert caught, f"Expected DataValidationError for inverse_rate={bad_inverse!r}"

    # rate=None with a non-None inverse_rate must raise DataValidationError
    unavailable_with_inverse = {
        "date": date(2021, 1, 1),
        "base_currency": "INR",
        "target_currency": "EUR",
        "rate": None,
        "inverse_rate": 80.0,
        "is_filled": False,
        "is_available": False,
        "pct_change": None,
        "classification": "Unavailable",
    }
    caught_unavail_inv = False
    try:
        prepare_processed_records([unavailable_with_inverse])
    except DataValidationError:
        caught_unavail_inv = True
    assert caught_unavail_inv

    # Correct explicit inverse_rate passes
    with_valid_inverse = dict(base_row)
    with_valid_inverse["inverse_rate"] = 80.0
    prepared_explicit = prepare_processed_records([with_valid_inverse])
    assert abs(prepared_explicit[0]["inverse_rate"] - 80.0) < 1e-9

    # Automatically calculated inverse_rate when not supplied
    prepared_auto = prepare_processed_records([base_row])
    assert abs(prepared_auto[0]["inverse_rate"] - 80.0) < 1e-9

    # Subnormal tiny rate (5e-324) causes 1.0 / rate to overflow -> DataValidationError
    overflow_row = dict(base_row)
    overflow_row["rate"] = 5e-324
    overflow_caught = False
    try:
        prepare_processed_records([overflow_row])
    except DataValidationError:
        overflow_caught = True
    assert overflow_caught, "Expected DataValidationError when calculated inverse overflows."


def test_loader_availability_flags_validation():
    """Verify availability and filled flag consistency rules in prepare_processed_records."""
    invalid_flag_records = [
        # rate=None with is_available=True
        {
            "date": date(2021, 1, 1),
            "base_currency": "INR",
            "target_currency": "EUR",
            "rate": None,
            "is_filled": False,
            "is_available": True,
            "pct_change": None,
            "classification": "Unavailable",
        },
        # Available rate with is_available=False
        {
            "date": date(2021, 1, 4),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0125,
            "is_filled": False,
            "is_available": False,
            "pct_change": None,
            "classification": "No History",
        },
        # Filled record with is_available=False
        {
            "date": date(2021, 1, 2),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0125,
            "is_filled": True,
            "is_available": False,
            "pct_change": None,
            "classification": "Filled",
        },
        # Unavailable record incorrectly marked as filled
        {
            "date": date(2021, 1, 1),
            "base_currency": "INR",
            "target_currency": "EUR",
            "rate": None,
            "is_filled": True,
            "is_available": False,
            "pct_change": None,
            "classification": "Unavailable",
        },
    ]

    for bad_record in invalid_flag_records:
        caught = False
        try:
            prepare_processed_records([bad_record])
        except DataValidationError:
            caught = True
        assert caught, f"Expected DataValidationError for flags in {bad_record!r}"

    # Non-Boolean values (0, 1, "True") must be rejected for both is_filled and is_available
    for bad_bool in (0, 1, "True"):
        bad_filled_row = {
            "date": date(2021, 1, 4),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0125,
            "is_filled": bad_bool,
            "is_available": True,
            "pct_change": None,
            "classification": "No History",
        }
        filled_bool_caught = False
        try:
            prepare_processed_records([bad_filled_row])
        except DataValidationError:
            filled_bool_caught = True
        assert filled_bool_caught, f"Expected DataValidationError for is_filled={bad_bool!r}"

        bad_avail_row = {
            "date": date(2021, 1, 4),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0125,
            "is_filled": False,
            "is_available": bad_bool,
            "pct_change": None,
            "classification": "No History",
        }
        avail_bool_caught = False
        try:
            prepare_processed_records([bad_avail_row])
        except DataValidationError:
            avail_bool_caught = True
        assert avail_bool_caught, f"Expected DataValidationError for is_available={bad_bool!r}"

    # Valid filled record and valid leading unavailable record pass
    valid_filled = {
        "date": date(2021, 1, 2),
        "base_currency": "INR",
        "target_currency": "USD",
        "rate": 0.0125,
        "is_filled": True,
        "is_available": True,
        "pct_change": None,
        "classification": "Filled",
    }
    valid_unavailable = {
        "date": date(2021, 1, 1),
        "base_currency": "INR",
        "target_currency": "EUR",
        "rate": None,
        "is_filled": False,
        "is_available": False,
        "pct_change": None,
        "classification": "Unavailable",
    }

    prepared = prepare_processed_records([valid_filled, valid_unavailable])
    assert len(prepared) == 2
    assert prepared[0]["classification"] == "Unavailable"
    assert prepared[0]["inverse_rate"] is None
    assert prepared[0]["is_filled"] is False
    assert prepared[0]["is_available"] is False
    assert prepared[1]["classification"] == "Filled"
    assert abs(prepared[1]["inverse_rate"] - 80.0) < 1e-9
    assert prepared[1]["is_filled"] is True
    assert prepared[1]["is_available"] is True


# ---------------------------------------------------------------------------
# Milestone 3, Part 6 Tests: Pipeline Architecture and Orchestration
# ---------------------------------------------------------------------------


def test_abstract_base_classes_cannot_be_instantiated():
    """Verify BaseExtractor, BaseTransformer, and BaseLoader cannot be instantiated directly."""
    for abc_class in (BaseExtractor, BaseTransformer, BaseLoader):
        caught = False
        try:
            abc_class()
        except TypeError:
            caught = True
        assert caught, f"{abc_class.__name__} must not be directly instantiable."


def test_concrete_adapters_and_dependency_validation():
    """Verify concrete adapters instantiate cleanly and invalid injections are rejected."""
    dummy_config = _make_test_config(tempfile.gettempdir())
    extractor = FrankfurterExtractor(dummy_config)
    transformer = ExchangeRateTransformer(dummy_config)
    loader = ExchangeRateLoader(dummy_config)

    assert isinstance(extractor, BaseExtractor)
    assert isinstance(transformer, BaseTransformer)
    assert isinstance(loader, BaseLoader)

    # Invalid dependency injections raise TypeError
    invalid_combos = [
        ("not-an-extractor", transformer, loader),
        (extractor, "not-a-transformer", loader),
        (extractor, transformer, "not-a-loader"),
    ]
    for bad_ext, bad_tr, bad_ld in invalid_combos:
        caught = False
        try:
            DataPipeline(bad_ext, bad_tr, bad_ld)
        except TypeError:
            caught = True
        assert caught, "DataPipeline must reject invalid injected components."

    # ChainedTransformer rejects non-sequences and invalid step types
    for bad_chain_arg in ("not-a-list", [transformer, "bad-step"]):
        caught = False
        try:
            ChainedTransformer(bad_chain_arg)
        except TypeError:
            caught = True
        assert caught, f"ChainedTransformer should reject {bad_chain_arg!r}"


def test_chained_transformer_order_and_empty_sequence():
    """Verify ChainedTransformer runs steps in sequence and handles empty lists."""

    class AddTagTransformer(BaseTransformer):
        def __init__(self, tag):
            self.tag = tag

        def transform(self, data):
            return list(data) + [self.tag]

    chained = ChainedTransformer([AddTagTransformer("first"), AddTagTransformer("second")])
    assert isinstance(chained, BaseTransformer)
    assert chained.transform(["start"]) == ["start", "first", "second"]

    empty_chain = ChainedTransformer([])
    sample_data = [{"id": 1}, {"id": 2}]
    assert empty_chain.transform(sample_data) == sample_data


def test_data_pipeline_execution_metrics_and_context_manager():
    """Verify full extract -> transform -> load workflow, metrics, privacy, and context manager."""

    class FakeExtractor(BaseExtractor):
        def extract(self):
            return [
                {
                    "base": "INR",
                    "rates": {
                        "2021-01-01": {"USD": 0.0136, "EUR": 0.0111},
                        "2021-01-03": {"USD": 0.0138, "EUR": 0.0112},
                    },
                }
            ]

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = {
            "api_base_url": "https://api.frankfurter.dev/v1",
            "base_currency": "INR",
            "targets": ["USD", "EUR"],
            "use_cache": True,
            "start_date": date(2021, 1, 1),
            "end_date": date(2021, 1, 3),
            "request_timeout": 10,
            "raw_data_dir": os.path.join(tmp_dir, "raw"),
            "processed_data_dir": os.path.join(tmp_dir, "processed"),
            "rejected_data_dir": os.path.join(tmp_dir, "rejected"),
        }

        extractor = FakeExtractor()
        transformer = ChainedTransformer([ExchangeRateTransformer(config)])
        loader = ExchangeRateLoader(config, rejected_records=[])

        with DataPipeline(extractor, transformer, loader) as pipeline:
            assert pipeline.get_metrics()["status"] == "pending"
            summary = pipeline.run()

        assert summary["status"] == "success"
        assert summary["start_time"] is not None
        assert summary["end_time"] is not None
        assert summary["duration_seconds"] >= 0.0
        # 2 dates * 2 currencies = 4 raw entries
        assert summary["extracted_count"] == 4
        # 3 calendar days * 2 currencies = 6 processed rows (2 filled for 2021-01-02)
        assert summary["valid_count"] == 6
        assert summary["filled_count"] == 2
        assert summary["unavailable_count"] == 0
        assert summary["rejected_count"] == 0
        assert summary["loaded_count"] == 6

        # Output files were actually written
        assert os.path.exists(summary["load_summary"]["csv_path"])
        assert os.path.exists(summary["load_summary"]["json_path"])
        assert os.path.exists(summary["load_summary"]["rejected_path"])

        # Private __metrics cannot be accessed directly or mutated via get_metrics()
        metrics_copy = pipeline.get_metrics()
        metrics_copy["status"] = "tampered"
        assert pipeline.get_metrics()["status"] == "success"

        private_attr_blocked = False
        try:
            _ = pipeline.__metrics
        except AttributeError:
            private_attr_blocked = True
        assert private_attr_blocked


def test_data_pipeline_with_concrete_frankfurter_adapter_and_failure_handling():
    """Verify FrankfurterExtractor integration (mocked HTTP) and failed status + re-raise on error."""
    catalog = {"INR": "Indian Rupee", "USD": "United States Dollar"}
    rates_2021 = {
        "base": "INR",
        "rates": {"2021-01-01": {"USD": 0.0136}},
    }

    def fake_get(url, params=None, timeout=10):
        if url.endswith("/currencies"):
            return FakeResponse(200, catalog)
        return FakeResponse(200, rates_2021)

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = {
            "api_base_url": "https://api.frankfurter.dev/v1",
            "base_currency": "INR",
            "targets": ["USD"],
            "use_cache": True,
            "start_date": date(2021, 1, 1),
            "end_date": date(2021, 1, 2),
            "request_timeout": 10,
            "raw_data_dir": os.path.join(tmp_dir, "raw"),
            "processed_data_dir": os.path.join(tmp_dir, "processed"),
            "rejected_data_dir": os.path.join(tmp_dir, "rejected"),
        }

        pipeline = DataPipeline(
            FrankfurterExtractor(config, request_func=fake_get, polite_delay=0),
            ExchangeRateTransformer(config),
            ExchangeRateLoader(config),
        )
        summary = pipeline.run()
        assert summary["status"] == "success"
        assert summary["extracted_count"] == 1
        assert summary["valid_count"] == 2
        assert summary["filled_count"] == 1
        assert summary["unavailable_count"] == 0
        assert summary["loaded_count"] == 2

    # Failure test: failing transformer sets status="failed", records duration, and re-raises original exception
    class GoodExtractor(BaseExtractor):
        def extract(self):
            return [{"dummy": 1}]

    class FailingTransformer(BaseTransformer):
        def transform(self, data):
            raise DataValidationError("simulated transformation failure")

    class UnusedLoader(BaseLoader):
        def load(self, data):
            raise AssertionError("Loader must not run when transformation fails.")

    failed_pipeline = DataPipeline(GoodExtractor(), FailingTransformer(), UnusedLoader())
    caught_original = False
    try:
        with failed_pipeline as p:
            p.run()
    except DataValidationError as error:
        caught_original = True
        assert str(error) == "simulated transformation failure"

    assert caught_original
    failed_metrics = failed_pipeline.get_metrics()
    assert failed_metrics["status"] == "failed"
    assert failed_metrics["start_time"] is not None
    assert failed_metrics["end_time"] is not None
    assert failed_metrics["duration_seconds"] >= 0.0
    assert failed_metrics["extracted_count"] == 1
    assert failed_metrics["loaded_count"] == 0


def test_data_pipeline_unavailable_filled_and_loader_summary_validation():
    """
    Verify unavailable_count, filled_count, valid_count, rejected_count, and
    strict validation of loader summary structures and counts.
    """

    class MixedExtractor(BaseExtractor):
        def extract(self):
            return [
                {
                    "base": "INR",
                    "rates": {
                        "2021-01-01": {"USD": 0.0136},
                        "2021-01-03": {"USD": 0.0138, "EUR": 0.0112},
                    },
                }
            ]

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = {
            "api_base_url": "https://api.frankfurter.dev/v1",
            "base_currency": "INR",
            "targets": ["USD", "EUR"],
            "use_cache": True,
            "start_date": date(2021, 1, 1),
            "end_date": date(2021, 1, 3),
            "request_timeout": 10,
            "raw_data_dir": os.path.join(tmp_dir, "raw"),
            "processed_data_dir": os.path.join(tmp_dir, "processed"),
            "rejected_data_dir": os.path.join(tmp_dir, "rejected"),
        }

        rejected = [{"date": "2021-01-01", "rate": -1, "reason": "Negative rate"}]
        pipeline = DataPipeline(
            MixedExtractor(),
            ExchangeRateTransformer(config),
            ExchangeRateLoader(config, rejected_records=rejected),
        )
        summary = pipeline.run()

        assert summary["status"] == "success"
        # 3 raw rate entries (USD Jan 1, USD Jan 3, EUR Jan 3)
        assert summary["extracted_count"] == 3
        # USD Jan 1 (real), USD Jan 2 (filled -> valid!), USD Jan 3 (real), EUR Jan 3 (real) = 4
        assert summary["valid_count"] == 4
        # USD Jan 2 = 1 filled; EUR Jan 1-2 unavailable do NOT count as filled
        assert summary["filled_count"] == 1
        # EUR Jan 1-2 = 2 unavailable
        assert summary["unavailable_count"] == 2
        # All 6 rows (including the 2 unavailable rows) were passed to loader and saved
        assert summary["loaded_count"] == 6
        assert summary["rejected_count"] == 1

        with open(summary["load_summary"]["json_path"], "r", encoding="utf-8") as f:
            saved_rows = json.load(f)
        assert len(saved_rows) == 6
        assert len([r for r in saved_rows if r["classification"] == "Unavailable"]) == 2

    # Invalid loader summaries and invalid counts must fail and set status="failed"
    class SimpleExtractor(BaseExtractor):
        def extract(self):
            return [{"id": 1}]

    class IdentityTransformer(BaseTransformer):
        def transform(self, data):
            return list(data)

    class BadReturnLoader(BaseLoader):
        def __init__(self, return_value):
            self.return_value = return_value

        def load(self, data):
            return self.return_value

    invalid_summaries = [
        None,
        [],
        "ok",
        {},
        {"processed_count": 1},
        {"rejected_count": 0},
        {"processed_count": -1, "rejected_count": 0},
        {"processed_count": 1, "rejected_count": -2},
        {"processed_count": 1.5, "rejected_count": 0},
        {"processed_count": "1", "rejected_count": 0},
        {"processed_count": True, "rejected_count": 0},
        {"processed_count": 1, "rejected_count": False},
    ]

    for bad_summary in invalid_summaries:
        bad_pipeline = DataPipeline(
            SimpleExtractor(),
            IdentityTransformer(),
            BadReturnLoader(bad_summary),
        )
        caught = False
        try:
            bad_pipeline.run()
        except ValueError:
            caught = True
        assert caught, f"Expected ValueError for bad loader summary: {bad_summary!r}"

        bad_metrics = bad_pipeline.get_metrics()
        assert bad_metrics["status"] == "failed"
        assert bad_metrics["start_time"] is not None
        assert bad_metrics["end_time"] is not None
        assert bad_metrics["duration_seconds"] >= 0.0

    # Non-list/tuple input returns (0, 0, 0); generic items count as valid only
    assert _count_valid_and_filled(None) == (0, 0, 0)
    assert _count_valid_and_filled("invalid") == (0, 0, 0)
    assert _count_valid_and_filled([{"id": 1}, {"id": 2}]) == (2, 0, 0)


# ---------------------------------------------------------------------------
# Milestone 3, Part 7 Tests: Business Analysis and Reporting
# ---------------------------------------------------------------------------


def _sample_analysis_dataset():
    """Build a small controlled dataset with real, filled, and unavailable rows."""
    return [
        # 2021-01-01: JPY is leading unavailable; USD & EUR start real
        {
            "date": date(2021, 1, 1),
            "base_currency": "INR",
            "target_currency": "JPY",
            "rate": None,
            "is_filled": False,
            "is_available": False,
            "pct_change": None,
            "classification": "Unavailable",
        },
        {
            "date": date(2021, 1, 1),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0100,
            "is_filled": False,
            "is_available": True,
            "pct_change": None,
            "classification": "No History",
        },
        {
            "date": date(2021, 1, 1),
            "base_currency": "INR",
            "target_currency": "EUR",
            "rate": 0.0100,
            "is_filled": False,
            "is_available": True,
            "pct_change": None,
            "classification": "No History",
        },
        # 2021-01-02: USD filled (must NOT affect Analysis 1, 2, 3, or 4); JPY starts real
        {
            "date": date(2021, 1, 2),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0100,
            "is_filled": True,
            "is_available": True,
            "pct_change": None,
            "classification": "Filled",
        },
        {
            "date": date(2021, 1, 2),
            "base_currency": "INR",
            "target_currency": "JPY",
            "rate": 1.5000,
            "is_filled": False,
            "is_available": True,
            "pct_change": None,
            "classification": "No History",
        },
        # 2021-01-04: USD weakens -10% (Big Move); EUR strengthens +2% (Big Move); JPY unchanged (1 real pct)
        {
            "date": date(2021, 1, 4),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0090,
            "is_filled": False,
            "is_available": True,
            "pct_change": -10.0,
            "classification": "Big Move",
        },
        {
            "date": date(2021, 1, 4),
            "base_currency": "INR",
            "target_currency": "EUR",
            "rate": 0.0102,
            "is_filled": False,
            "is_available": True,
            "pct_change": 2.0,
            "classification": "Big Move",
        },
        {
            "date": date(2021, 1, 4),
            "base_currency": "INR",
            "target_currency": "JPY",
            "rate": 1.5000,
            "is_filled": False,
            "is_available": True,
            "pct_change": 0.0,
            "classification": "Stable",
        },
        # 2022-02-10: USD strengthens +20% vs Jan 4 (Big Move); EUR +1% (Big Move)
        {
            "date": date(2022, 2, 10),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0108,
            "is_filled": False,
            "is_available": True,
            "pct_change": 20.0,
            "classification": "Big Move",
        },
        {
            "date": date(2022, 2, 10),
            "base_currency": "INR",
            "target_currency": "EUR",
            "rate": 0.010302,
            "is_filled": False,
            "is_available": True,
            "pct_change": 1.0,
            "classification": "Big Move",
        },
        # 2022-02-11: filled day for USD & EUR (even if mislabeled in bad test, excluded via _is_real_observation)
        {
            "date": date(2022, 2, 11),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0108,
            "is_filled": True,
            "is_available": True,
            "pct_change": None,
            "classification": "Filled",
        },
        {
            "date": date(2022, 2, 11),
            "base_currency": "INR",
            "target_currency": "EUR",
            "rate": 0.010302,
            "is_filled": True,
            "is_available": True,
            "pct_change": None,
            "classification": "Filled",
        },
    ]


def test_analysis_1_and_2_inr_movement_ranking_and_volatility():
    """Verify INR movement direction, ranking, sample stdev volatility, and insufficient data."""
    records = _sample_analysis_dataset()

    inr_result = analyze_inr_movement(records)
    ranked = inr_result["ranked"]
    # Overall real period:
    # USD: 0.0100 -> 0.0108 (+8.0%, Strengthened)
    # EUR: 0.0100 -> 0.010302 (+3.02%, Strengthened)
    # JPY: 1.5000 -> 1.5000 (0.0%, Unchanged)
    assert [r["target_currency"] for r in ranked] == ["USD", "EUR", "JPY"]
    assert ranked[0]["direction"] == "Strengthened"
    assert abs(ranked[0]["pct_change"] - 8.0) < 1e-9
    assert ranked[1]["direction"] == "Strengthened"
    assert abs(ranked[1]["pct_change"] - 3.02) < 1e-9
    assert ranked[2]["direction"] == "Unchanged"
    assert ranked[2]["pct_change"] == 0.0

    # Weakening check: if rate drops from 0.0200 to 0.0180 -> -10% (Weakened)
    weak_records = [
        {
            "date": date(2021, 1, 1),
            "target_currency": "GBP",
            "rate": 0.0200,
            "is_filled": False,
            "is_available": True,
        },
        {
            "date": date(2021, 1, 2),
            "target_currency": "GBP",
            "rate": 0.0180,
            "is_filled": False,
            "is_available": True,
        },
    ]
    weak_res = analyze_inr_movement(weak_records)["ranked"][0]
    assert weak_res["direction"] == "Weakened"
    assert abs(weak_res["pct_change"] - (-10.0)) < 1e-9

    # Analysis 2: Volatility
    vol = analyze_volatility(records)
    # USD has [-10.0, 20.0] -> stdev ~ 21.2132; EUR has [2.0, 1.0] -> stdev ~ 0.7071; JPY has only [0.0] -> insufficient
    assert vol["most_volatile"] == "USD"
    by_curr = {item["target_currency"]: item for item in vol["all_currencies"]}
    assert by_curr["USD"]["observation_count"] == 2
    assert by_curr["EUR"]["observation_count"] == 2
    assert by_curr["USD"]["stdev_pct"] > by_curr["EUR"]["stdev_pct"]
    assert by_curr["JPY"]["stdev_pct"] is None
    assert "Insufficient" in by_curr["JPY"]["status"]


def test_analysis_3_and_4_big_moves_and_best_usd_conversion():
    """Verify Big Move counts per currency/year and best/worst USD conversion over last 12 months."""
    records = _sample_analysis_dataset()

    bm = analyze_big_moves_per_year(records)
    assert bm["years"] == [2021, 2022]
    assert bm["counts_by_currency"]["USD"][2021] == 1
    assert bm["counts_by_currency"]["USD"][2022] == 1
    assert bm["counts_by_currency"]["EUR"][2021] == 1
    assert bm["counts_by_currency"]["EUR"][2022] == 1
    assert bm["counts_by_currency"]["JPY"][2021] == 0
    assert bm["totals_by_currency"]["USD"] == 2

    # Analysis 4: 12 months ending 2022-02-28 -> months 2021-03 .. 2022-02
    # Add two real USD observations in 2022-02 plus one filled day with a higher rate that MUST be ignored
    conv_records = list(records) + [
        {
            "date": date(2022, 2, 15),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0120,
            "is_filled": False,
            "is_available": True,
        },
        {
            "date": date(2022, 2, 16),
            "base_currency": "INR",
            "target_currency": "USD",
            "rate": 0.0150,
            "is_filled": True,
            "is_available": True,
        },
    ]
    conv = analyze_best_usd_conversion(conv_records, end_date=date(2022, 2, 28))
    assert len(conv["months"]) == 12
    assert conv["months"][0]["month"] == "2021-03"
    assert conv["months"][0]["status"] == "No real USD observations"
    assert conv["months"][0]["best_usd"] is None

    feb_2022 = conv["months"][-1]
    assert feb_2022["month"] == "2022-02"
    assert feb_2022["best_date"] == "2022-02-15"
    assert abs(feb_2022["best_usd"] - 1200.0) < 1e-9
    assert feb_2022["worst_date"] == "2022-02-10"
    assert abs(feb_2022["worst_usd"] - 1080.0) < 1e-9
    assert abs(feb_2022["difference_usd"] - 120.0) < 1e-9


def test_analysis_5_and_6_cross_rate_gap_filling_and_empty_dataset():
    """Verify USD->JPY cross-rate comparison, gap-filling stats, and empty dataset safety."""
    records = _sample_analysis_dataset()

    # Matching date 2021-01-04: JPY=1.5000, USD=0.0090 -> derived = 1.5 / 0.009 = 166.6667
    direct_payload = {
        "amount": 1.0,
        "base": "USD",
        "date": "2021-01-04",
        "rates": {"JPY": 166.0},
    }
    cr = analyze_usd_jpy_cross_rate(records, direct_payload)
    assert cr["status"] == "ok"
    assert cr["date"] == "2021-01-04"
    expected_derived = 1.5000 / 0.0090
    assert abs(cr["derived_rate"] - expected_derived) < 1e-9
    assert cr["direct_rate"] == 166.0
    assert abs(cr["absolute_diff"] - abs(expected_derived - 166.0)) < 1e-9

    # Missing matching date (2021-01-02 has filled USD and real JPY -> no matching real USD)
    no_match = analyze_usd_jpy_cross_rate(
        records,
        {"base": "USD", "date": "2021-01-02", "rates": {"JPY": 150.0}},
    )
    assert no_match["status"] == "no_matching_date"
    assert no_match["derived_rate"] is None

    # Mocked fetch_direct_usd_jpy_rate with temporary cache directory
    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg = {
            "api_base_url": "https://api.frankfurter.dev/v1",
            "base_currency": "INR",
            "targets": ["USD", "JPY"],
            "use_cache": True,
            "start_date": date(2021, 1, 1),
            "end_date": date(2021, 1, 4),
            "request_timeout": 10,
            "raw_data_dir": tmp_dir,
        }
        api_calls = []

        def fake_cross_get(url, params=None, timeout=10):
            api_calls.append((url, params))
            return FakeResponse(200, direct_payload)

        fetched = fetch_direct_usd_jpy_rate(cfg, request_func=fake_cross_get)
        assert fetched["rates"]["JPY"] == 166.0
        assert len(api_calls) == 1
        assert api_calls[0][1] == {"base": "USD", "symbols": "JPY"}

        # Second call loads from cache with 0 additional HTTP requests
        cached_again = fetch_direct_usd_jpy_rate(cfg, request_func=fake_cross_get)
        assert cached_again == fetched
        assert len(api_calls) == 1

        # Generate report.md into temp directory
        report_path = os.path.join(tmp_dir, "report.md")
        report_res = generate_report(
            records,
            cfg,
            output_path=report_path,
            direct_usd_jpy_payload=direct_payload,
        )
        assert os.path.exists(report_res["report_path"])
        with open(report_path, "r", encoding="utf-8") as f:
            report_text = f.read()
        assert "INR Strengthening and Weakening" in report_text
        assert "Most Volatile Currency" in report_text
        assert "Gap-Filled Calendar Days Summary" in report_text

    # Analysis 6: Gap-filling stats on _sample_analysis_dataset() (12 total: 8 real, 3 filled, 1 unavailable)
    gf = analyze_gap_filling(records)
    assert gf["total_records"] == 12
    assert gf["real_records"] == 8
    assert gf["filled_records"] == 3
    assert gf["unavailable_records"] == 1
    assert abs(gf["filled_percentage"] - 25.0) < 1e-9
    assert abs(gf["unavailable_percentage"] - (1 / 12 * 100)) < 1e-9
    assert gf["total_calendar_dates"] == 5
    assert gf["filled_calendar_dates"] == 2

    # Empty dataset safety (no division-by-zero, clean report generation)
    empty_cfg = {
        "base_currency": "INR",
        "targets": ["USD"],
        "start_date": date(2021, 1, 1),
        "end_date": date(2021, 1, 3),
        "use_cache": False,
        "api_base_url": "https://api.frankfurter.dev/v1",
    }
    empty_analyses = run_all_analyses([], empty_cfg)
    assert empty_analyses["inr_movement"]["ranked"] == []
    assert empty_analyses["volatility"]["most_volatile"] is None
    assert empty_analyses["gap_filling"]["total_records"] == 0
    assert empty_analyses["gap_filling"]["filled_percentage"] == 0.0
    assert empty_analyses["cross_rate"]["status"] == "unavailable"


def test_cross_year_boundary_reconciliation():
    """
    Verify why raw extracted count across yearly Frankfurter chunks can exceed
    unique real observations: Jan 1 holiday rollback causes 1 prior-year date per chunk.
    """
    # Simulate 2 yearly chunks where 2021 includes 2020-12-31 (before start_date)
    # and 2022 includes 2021-12-31 (already present in 2021 chunk)
    raw_chunks = [
        {
            "base": "INR",
            "rates": {
                "2020-12-31": {"USD": 0.0135, "EUR": 0.0110},
                "2021-12-31": {"USD": 0.0134, "EUR": 0.0118},
            },
        },
        {
            "base": "INR",
            "rates": {
                "2021-12-31": {"USD": 0.0134, "EUR": 0.0118},
                "2022-01-03": {"USD": 0.0133, "EUR": 0.0117},
            },
        },
    ]
    config = {
        "base_currency": "INR",
        "targets": ["USD", "EUR"],
        "start_date": date(2021, 12, 31),
        "end_date": date(2022, 1, 3),
    }

    # Raw has 4 dates * 2 currencies = 8 entries; 2 are filtered (< 2021-12-31)
    # and 2 are cross-year duplicates (2021-12-31), leaving 4 unique real observations
    transformed = transform_exchange_rates(raw_chunks, config)
    real_count = len([r for r in transformed if r["is_available"] and not r["is_filled"]])
    filled_count = len([r for r in transformed if r["is_filled"]])
    assert real_count == 4
    # 2022-01-01 and 2022-01-02 are weekend gap-filled * 2 currencies = 4 filled rows
    assert filled_count == 4
    # 4 real + 4 filled = 8 total calendar rows (4 days * 2 currencies)
    assert len(transformed) == 8


# ---------------------------------------------------------------------------
# Milestone 5 Tests: Rejected-Record Handling and Pipeline Integration
# ---------------------------------------------------------------------------


def test_validate_records_with_rejections_missing_fields_currencies_and_rates():
    """Verify record-level validation quarantines invalid rows with reasons while keeping valid rows."""
    mixed_records = [
        # Valid record
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "USD", "rate": 0.0136},
        # Missing required field ('rate')
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "EUR"},
        # Invalid target currency code
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "XYZ", "rate": 0.02},
        # Invalid base currency
        {"date": date(2021, 1, 1), "base_currency": "USD", "target_currency": "EUR", "rate": 0.85},
        # Non-positive / invalid rates (0, negative, Boolean, string, NaN)
        {"date": date(2021, 1, 2), "base_currency": "INR", "target_currency": "USD", "rate": 0},
        {"date": date(2021, 1, 2), "base_currency": "INR", "target_currency": "EUR", "rate": -0.01},
        {"date": date(2021, 1, 3), "base_currency": "INR", "target_currency": "USD", "rate": True},
        {"date": date(2021, 1, 3), "base_currency": "INR", "target_currency": "EUR", "rate": "0.011"},
        {"date": date(2021, 1, 4), "base_currency": "INR", "target_currency": "USD", "rate": math.nan},
    ]

    valid, rejected = validate_records_with_rejections(
        mixed_records,
        base_currency="INR",
        targets=["USD", "EUR"],
    )

    assert len(valid) == 1
    assert valid[0]["target_currency"] == "USD"
    assert valid[0]["rate"] == 0.0136

    assert len(rejected) == 8
    for entry in rejected:
        assert isinstance(entry["reason"], str) and len(entry["reason"]) > 0
    assert "Missing required field 'rate'" in rejected[0]["reason"]
    assert "target_currency" in rejected[1]["reason"]
    assert "base_currency" in rejected[2]["reason"]

    # Direct check of flatten_api_responses_with_rejections & transform_exchange_rates_with_rejections
    raw_with_bad_date_and_rate = [
        {
            "base": "INR",
            "rates": {
                "2021-13-45": {"USD": 0.0136},
                "2021-01-01": "not-a-dict",
                "2021-01-02": {"USD": 0.0136, "": 0.5, "EUR": -1.0},
            },
        }
    ]
    flat_ok, flat_bad = flatten_api_responses_with_rejections(raw_with_bad_date_and_rate)
    assert len(flat_ok) == 2
    assert len(flat_bad) == 3

    tr_ok, tr_bad = transform_exchange_rates_with_rejections(
        raw_with_bad_date_and_rate,
        {
            "base_currency": "INR",
            "targets": ["USD", "EUR"],
            "start_date": date(2021, 1, 1),
            "end_date": date(2021, 1, 2),
        },
    )
    assert len(tr_bad) == 4
    assert len([r for r in tr_ok if r["is_available"]]) == 1


def test_pipeline_mixed_valid_and_rejected_records_saved_accurately():
    """Verify mixed valid/invalid raw payloads quarantine bad rows and load valid rows cleanly."""

    class MixedQualityExtractor(BaseExtractor):
        def extract(self):
            return [
                {
                    "base": "INR",
                    "rates": {
                        # Valid USD on Jan 1; invalid negative EUR and unknown XYZ on Jan 1
                        "2021-01-01": {"USD": 0.0136, "EUR": -0.011, "XYZ": 0.5},
                        # Invalid date key on Jan 99
                        "2021-99-99": {"USD": 0.0137},
                        # Valid USD & EUR on Jan 3 (Jan 2 will be filled for USD; Jan 1-2 unavailable for EUR)
                        "2021-01-03": {"USD": 0.0138, "EUR": 0.0112},
                    },
                }
            ]

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = {
            "api_base_url": "https://api.frankfurter.dev/v1",
            "base_currency": "INR",
            "targets": ["USD", "EUR"],
            "use_cache": True,
            "start_date": date(2021, 1, 1),
            "end_date": date(2021, 1, 3),
            "request_timeout": 10,
            "raw_data_dir": os.path.join(tmp_dir, "raw"),
            "processed_data_dir": os.path.join(tmp_dir, "processed"),
            "rejected_data_dir": os.path.join(tmp_dir, "rejected"),
        }

        with DataPipeline(
            MixedQualityExtractor(),
            ChainedTransformer([ExchangeRateTransformer(config)]),
            ExchangeRateLoader(config),
        ) as pipeline:
            summary = pipeline.run()

        assert summary["status"] == "success"
        # Raw entries: 3 (Jan 1) + 1 (2021-99-99) + 2 (Jan 3) = 6
        assert summary["extracted_count"] == 6
        # 3 rejected (EUR -0.011, XYZ 0.5, bad date 2021-99-99)
        assert summary["rejected_count"] == 3
        # Valid processed rows: USD Jan 1 (real), USD Jan 2 (filled), USD Jan 3 (real), EUR Jan 3 (real) = 4
        assert summary["valid_count"] == 4
        assert summary["filled_count"] == 1
        # Unavailable processed rows: EUR Jan 1, EUR Jan 2 = 2
        assert summary["unavailable_count"] == 2
        # Loaded processed rows = 4 valid + 2 unavailable = 6 (rejected rows excluded!)
        assert summary["loaded_count"] == 6

        # Verify rejected_records.json contains the 3 rejected records with reasons
        rejected_path = summary["load_summary"]["rejected_path"]
        assert os.path.exists(rejected_path)
        with open(rejected_path, "r", encoding="utf-8") as f:
            saved_rejected = json.load(f)
        assert len(saved_rejected) == 3
        for item in saved_rejected:
            assert isinstance(item["reason"], str) and item["reason"].strip()

        # Verify processed CSV/JSON exclude XYZ and negative EUR
        with open(summary["load_summary"]["json_path"], "r", encoding="utf-8") as f:
            saved_processed = json.load(f)
        assert len(saved_processed) == 6
        assert all(row["target_currency"] in ("USD", "EUR") for row in saved_processed)
        assert all(row["rate"] is None or row["rate"] > 0 for row in saved_processed)


def test_pipeline_all_records_rejected_fails_cleanly():
    """Verify that when all records are invalid, rejected file is saved and pipeline fails cleanly."""

    class AllBadExtractor(BaseExtractor):
        def extract(self):
            return [
                {
                    "base": "INR",
                    "rates": {
                        "2021-01-01": {"USD": -0.01, "XYZ": 0.5},
                        "2021-13-45": {"USD": 0.0136},
                    },
                }
            ]

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = {
            "api_base_url": "https://api.frankfurter.dev/v1",
            "base_currency": "INR",
            "targets": ["USD", "EUR"],
            "use_cache": True,
            "start_date": date(2021, 1, 1),
            "end_date": date(2021, 1, 3),
            "request_timeout": 10,
            "raw_data_dir": os.path.join(tmp_dir, "raw"),
            "processed_data_dir": os.path.join(tmp_dir, "processed"),
            "rejected_data_dir": os.path.join(tmp_dir, "rejected"),
        }

        pipeline = DataPipeline(
            AllBadExtractor(),
            ExchangeRateTransformer(config),
            ExchangeRateLoader(config),
        )

        caught = False
        try:
            with pipeline as p:
                p.run()
        except DataValidationError:
            caught = True

        assert caught, "Pipeline must raise DataValidationError when all records are rejected."
        metrics = pipeline.get_metrics()
        assert metrics["status"] == "failed"
        assert metrics["extracted_count"] == 3
        assert metrics["valid_count"] == 0
        assert metrics["filled_count"] == 0
        assert metrics["unavailable_count"] == 0
        assert metrics["loaded_count"] == 0
        assert metrics["rejected_count"] == 3

        # Processed CSV/JSON must NOT be written as a false successful load
        assert not os.path.exists(os.path.join(config["processed_data_dir"], "exchange_rates.csv"))
        assert not os.path.exists(os.path.join(config["processed_data_dir"], "exchange_rates.json"))

        # Rejected records MUST still be persisted with reasons for inspection
        rejected_file = os.path.join(config["rejected_data_dir"], "rejected_records.json")
        assert os.path.exists(rejected_file)
        with open(rejected_file, "r", encoding="utf-8") as f:
            rejected_data = json.load(f)
        assert len(rejected_data) == 3
        assert all(entry.get("reason") for entry in rejected_data)


def test_unexpected_programming_errors_propagate():
    """Verify unexpected non-validation errors are never silently treated as rejected records."""
    import src.transformers as transformers_mod

    original_validate_record = transformers_mod.validate_record

    def broken_validate_record(record, expected_base, allowed_targets):
        raise RuntimeError("unexpected programming bug")

    transformers_mod.validate_record = broken_validate_record
    propagated = False
    try:
        validate_records_with_rejections(
            [{"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "USD", "rate": 0.01}],
            "INR",
            ["USD"],
        )
    except RuntimeError as error:
        propagated = True
        assert "unexpected programming bug" in str(error)
    finally:
        transformers_mod.validate_record = original_validate_record

    assert propagated


def run_all_tests():
    """Run all Part 1, Part 2, Part 3, Part 4, Part 5, Part 6, and Part 7 plain-assert tests."""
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

    # Part 3 tests
    test_flatten_nested_api_responses_and_preserve_raw()
    test_filter_date_range_start_and_end()
    test_validate_records_invalid_dates_currencies_and_rates()
    test_duplicate_identical_and_conflicting_records()
    test_gap_filling_weekends_holidays_and_leading_unavailable()
    test_percentage_change_boundaries_and_real_observation_comparison()

    # Part 4 tests
    test_exchange_rate_creation_and_invalid_inputs()
    test_exchange_rate_property_setter_and_inverse()
    test_exchange_rate_equality_and_repr()
    test_exchange_rate_from_api_and_pct_change()

    # Part 5 tests
    test_save_processed_csv_and_json_contents_dates_and_nones()
    test_save_rejected_records_separately()
    test_loader_empty_inputs_and_idempotency()
    test_loader_invalid_inputs_conflicts_and_atomic_write_safety()
    test_loader_inverse_rate_validation()
    test_loader_availability_flags_validation()

    # Part 6 tests
    test_abstract_base_classes_cannot_be_instantiated()
    test_concrete_adapters_and_dependency_validation()
    test_chained_transformer_order_and_empty_sequence()
    test_data_pipeline_execution_metrics_and_context_manager()
    test_data_pipeline_with_concrete_frankfurter_adapter_and_failure_handling()
    test_data_pipeline_unavailable_filled_and_loader_summary_validation()

    # Part 7 tests
    test_analysis_1_and_2_inr_movement_ranking_and_volatility()
    test_analysis_3_and_4_big_moves_and_best_usd_conversion()
    test_analysis_5_and_6_cross_rate_gap_filling_and_empty_dataset()
    test_cross_year_boundary_reconciliation()

    # Milestone 5 tests
    test_validate_records_with_rejections_missing_fields_currencies_and_rates()
    test_pipeline_mixed_valid_and_rejected_records_saved_accurately()
    test_pipeline_all_records_rejected_fails_cleanly()
    test_unexpected_programming_errors_propagate()

    print("All Milestone 3 & Milestone 5 checks passed successfully!")


if __name__ == "__main__":
    run_all_tests()
