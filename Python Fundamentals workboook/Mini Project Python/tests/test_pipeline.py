"""
Tests for Currency Exchange Rate Tracker.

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

# Ensure project root is on sys.path so `src` imports work
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.config import load_config, parse_bool, parse_date, parse_targets, validate_config
from src.exceptions import APIExtractionError, DataValidationError, UnknownCurrencyError
from src.extractors import (
    _parse_retry_after,
    extract_historical_rates,
    fetch_with_retry,
    get_currencies_cache_path,
    get_year_cache_path,
    validate_currencies,
    year_windows,
)
from src.loaders import (
    PROCESSED_COLUMNS,
    save_outputs,
    save_processed_csv,
    save_processed_json,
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
from src.transformers import (
    calculate_percentage_change,
    classify_daily_movements,
    classify_movement,
    deduplicate_records,
    fill_missing_dates,
    filter_by_date_range,
    flatten_api_responses,
    sort_records,
    transform_exchange_rates,
    validate_records,
)


class FakeResponse:
    """Simple fake HTTP response for offline API tests."""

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


def _make_test_config(tmp_dir, targets=None, use_cache=True, start=date(2021, 1, 1), end=date(2022, 6, 30)):
    """Build a small test config pointing to temporary directories."""
    return {
        "api_base_url": "https://api.frankfurter.dev/v1",
        "base_currency": "INR",
        "targets": targets if targets is not None else ["USD", "EUR"],
        "use_cache": use_cache,
        "start_date": start,
        "end_date": end,
        "request_timeout": 10,
        "raw_data_dir": os.path.join(tmp_dir, "raw"),
        "processed_data_dir": os.path.join(tmp_dir, "processed"),
        "rejected_data_dir": os.path.join(tmp_dir, "rejected"),
    }


# ---------------------------------------------------------------------------
# 1. Configuration & Custom Exceptions
# ---------------------------------------------------------------------------


def test_load_and_validate_config():
    """Verify `.env` settings load into proper types and invalid configs fail."""
    config = load_config()
    assert config["api_base_url"] == "https://api.frankfurter.dev/v1"
    assert config["base_currency"] == "INR"
    assert config["targets"] == ["USD", "EUR", "GBP", "JPY", "AUD", "SGD"]
    assert type(config["use_cache"]) is bool
    assert config["start_date"] == date(2021, 1, 1)
    assert config["end_date"] == date.today()
    assert config["request_timeout"] == 10

    assert parse_targets(" usd, eur , , usd ") == ["USD", "EUR"]
    assert parse_bool("true") is True
    assert parse_bool("FALSE") is False

    for bad_call in (
        lambda: parse_bool("maybe"),
        lambda: parse_date("2021-13-45"),
        lambda: validate_config(dict(config, start_date=date(2099, 1, 1))),
    ):
        caught = False
        try:
            bad_call()
        except ValueError:
            caught = True
        assert caught


def test_custom_exceptions():
    """Verify custom exceptions inherit from Exception and keep messages."""
    for exc_class in (UnknownCurrencyError, APIExtractionError, DataValidationError):
        assert issubclass(exc_class, Exception)
        caught = False
        try:
            raise exc_class("sample message")
        except exc_class as error:
            caught = True
            assert str(error) == "sample message"
        assert caught


# ---------------------------------------------------------------------------
# 2. Extraction, Currency Validation, Caching & Retries
# ---------------------------------------------------------------------------


def test_year_windows():
    """Verify date ranges split cleanly by calendar year and reject reversed dates."""
    assert year_windows(date(2021, 1, 1), date(2023, 6, 30)) == [
        (date(2021, 1, 1), date(2021, 12, 31)),
        (date(2022, 1, 1), date(2022, 12, 31)),
        (date(2023, 1, 1), date(2023, 6, 30)),
    ]
    assert year_windows(date(2021, 3, 15), date(2022, 8, 10)) == [
        (date(2021, 3, 15), date(2021, 12, 31)),
        (date(2022, 1, 1), date(2022, 8, 10)),
    ]

    caught = False
    try:
        year_windows(date(2024, 1, 2), date(2024, 1, 1))
    except ValueError:
        caught = True
    assert caught


def test_currency_validation_stops_before_historical_api():
    """Verify bad target code raises UnknownCurrencyError before any time-series call."""
    catalog = {"INR": "Indian Rupee", "USD": "United States Dollar", "EUR": "Euro"}
    assert validate_currencies(["USD", "EUR"], catalog, base_currency="INR") is True

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = _make_test_config(tmp_dir, targets=["USD", "XYZ"])
        called_urls = []

        def fake_get(url, params=None, timeout=10):
            called_urls.append(url)
            if url.endswith("/currencies"):
                return FakeResponse(200, catalog)
            raise AssertionError("Historical endpoint must not be called for invalid targets.")

        caught = False
        try:
            extract_historical_rates(config, request_func=fake_get, polite_delay=0)
        except UnknownCurrencyError as error:
            caught = True
            assert "XYZ" in str(error)

        assert caught
        assert called_urls == ["https://api.frankfurter.dev/v1/currencies"]


def test_extract_fetches_and_caches_raw_json():
    """Verify missing cache fetches yearly data with params/timeout and saves raw JSON."""
    catalog = {"INR": "Indian Rupee", "USD": "US Dollar", "EUR": "Euro"}
    payload_2021 = {"base": "INR", "rates": {"2021-01-04": {"USD": 0.0136, "EUR": 0.0111}}}
    payload_2022 = {"base": "INR", "rates": {"2022-01-03": {"USD": 0.0134, "EUR": 0.0118}}}

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = _make_test_config(tmp_dir, targets=["USD", "EUR"], use_cache=True)
        calls = []

        def fake_get(url, params=None, timeout=10):
            calls.append((url, params, timeout))
            if url.endswith("/currencies"):
                return FakeResponse(200, catalog)
            if "2021-01-01..2021-12-31" in url:
                return FakeResponse(200, payload_2021)
            return FakeResponse(200, payload_2022)

        results = extract_historical_rates(config, request_func=fake_get, polite_delay=0)

        assert len(calls) == 3
        assert calls[1][1] == {"base": "INR", "symbols": "USD,EUR"}
        assert calls[1][2] == 10
        assert results[0]["rates"]["2021-01-04"]["USD"] == 0.0136
        assert os.path.exists(get_currencies_cache_path(config["raw_data_dir"]))
        assert os.path.exists(
            get_year_cache_path(config["raw_data_dir"], "INR", date(2021, 1, 1), date(2021, 12, 31))
        )


def test_extract_cache_hit_and_bypass():
    """Verify USE_CACHE=True avoids API requests and USE_CACHE=False bypasses cache."""
    catalog = {"INR": "Indian Rupee", "USD": "US Dollar"}
    cached_2021 = {"base": "INR", "rates": {"2021-01-04": {"USD": 0.0111}}}
    fresh_2021 = {"base": "INR", "rates": {"2021-01-04": {"USD": 0.0136}}}

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = _make_test_config(tmp_dir, targets=["USD"], use_cache=True, end=date(2021, 12, 31))
        os.makedirs(config["raw_data_dir"], exist_ok=True)
        with open(get_currencies_cache_path(config["raw_data_dir"]), "w", encoding="utf-8") as f:
            json.dump(catalog, f)
        year_path = get_year_cache_path(config["raw_data_dir"], "INR", date(2021, 1, 1), date(2021, 12, 31))
        with open(year_path, "w", encoding="utf-8") as f:
            json.dump(cached_2021, f)

        def fail_if_called(url, params=None, timeout=10):
            raise AssertionError("API should not be called when USE_CACHE=True.")

        cached_results = extract_historical_rates(config, request_func=fail_if_called, polite_delay=0)
        assert cached_results[0]["rates"]["2021-01-04"]["USD"] == 0.0111

        # With use_cache=False, existing cache is bypassed and fresh data is fetched
        config["use_cache"] = False
        api_calls = []

        def fake_fresh_get(url, params=None, timeout=10):
            api_calls.append(url)
            if url.endswith("/currencies"):
                return FakeResponse(200, catalog)
            return FakeResponse(200, fresh_2021)

        fresh_results = extract_historical_rates(config, request_func=fake_fresh_get, polite_delay=0)
        assert len(api_calls) == 2
        assert fresh_results[0]["rates"]["2021-01-04"]["USD"] == 0.0136


def test_fetch_retry_backoff_and_429():
    """Verify 2s/4s/8s retry delays, HTTP 429 Retry-After (numeric & HTTP-date), and 404 fail-fast."""
    sleep_calls = []
    original_sleep = time.sleep
    time.sleep = lambda seconds: sleep_calls.append(seconds)

    try:
        # 1. Network error retries 2s, 4s, 8s then raises APIExtractionError
        sleep_calls.clear()

        def raise_network_error(url, params=None, timeout=10):
            raise requests.exceptions.ConnectionError("network down")

        caught_net = False
        try:
            fetch_with_retry(
                "https://api.frankfurter.dev/v1/currencies",
                polite_delay=0,
                request_func=raise_network_error,
            )
        except APIExtractionError:
            caught_net = True
        assert caught_net
        assert sleep_calls == [2, 4, 8]

        # 2. HTTP 429 respects numeric Retry-After header and succeeds on retry
        sleep_calls.clear()
        attempts = {"count": 0}

        def rate_limit_then_ok(url, params=None, timeout=10):
            attempts["count"] += 1
            if attempts["count"] == 1:
                return FakeResponse(429, headers={"Retry-After": "3"})
            return FakeResponse(200, {"USD": "US Dollar"})

        data = fetch_with_retry(
            "https://api.frankfurter.dev/v1/currencies",
            polite_delay=0,
            request_func=rate_limit_then_ok,
        )
        assert data == {"USD": "US Dollar"}
        assert sleep_calls == [3.0]

        # 3. HTTP-date Retry-After is supported
        future_http_date = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=5))
        assert 1.0 <= _parse_retry_after(future_http_date, fallback_seconds=2) <= 6.0
        assert _parse_retry_after("Wed, 21 Oct 2015 07:28:00 GMT", fallback_seconds=4) == 4

        # 4. Non-retryable HTTP 404 fails immediately with no retries
        sleep_calls.clear()
        caught_404 = False
        try:
            fetch_with_retry(
                "https://api.frankfurter.dev/v1/latest",
                polite_delay=0,
                request_func=lambda url, params=None, timeout=10: FakeResponse(404, {"message": "not found"}),
            )
        except APIExtractionError as error:
            caught_404 = True
            assert "404" in str(error)
        assert caught_404
        assert sleep_calls == []
    finally:
        time.sleep = original_sleep


# ---------------------------------------------------------------------------
# 3. Transformation, Validation, Gap Filling & Classification
# ---------------------------------------------------------------------------


def test_flatten_and_filter_records():
    """Verify nested JSON flattening (without mutating raw data) and date-range filtering."""
    raw_payload = {
        "base": "INR",
        "rates": {
            "2020-12-31": {"USD": 0.0135},
            "2021-01-01": {"USD": 0.0136, "EUR": 0.0111},
            "2021-01-05": {"USD": 0.0137},
        },
    }
    snapshot = copy.deepcopy(raw_payload)
    flat_records, flat_rejected = flatten_api_responses([raw_payload])

    assert raw_payload == snapshot
    assert flat_rejected == []
    assert len(flat_records) == 4
    assert flat_records[1]["date"] == date(2021, 1, 1)
    assert flat_records[1]["base_currency"] == "INR"

    filtered = filter_by_date_range(flat_records, date(2021, 1, 1), date(2021, 1, 4))
    assert [r["date"] for r in filtered] == [date(2021, 1, 1), date(2021, 1, 1)]


def test_validate_deduplicate_and_reject_records():
    """Verify invalid records are quarantined with reasons and conflicting duplicates fail."""
    mixed = [
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "USD", "rate": 0.0136},
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "EUR"},  # missing rate
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "XYZ", "rate": 0.5},
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "USD", "rate": -0.01},
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "USD", "rate": True},
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "USD", "rate": math.nan},
    ]
    valid, rejected = validate_records(mixed, base_currency="INR", targets=["USD", "EUR"])
    assert len(valid) == 1
    assert len(rejected) == 5
    assert all(isinstance(item["reason"], str) and item["reason"] for item in rejected)

    # Identical duplicate is ignored; conflicting duplicate raises DataValidationError
    identical = [valid[0], dict(valid[0])]
    assert len(deduplicate_records(identical)) == 1

    conflicting = [valid[0], dict(valid[0], rate=0.0200)]
    conflict_caught = False
    try:
        deduplicate_records(conflicting)
    except DataValidationError:
        conflict_caught = True
    assert conflict_caught


def test_gap_filling_and_unavailable_leading():
    """Verify complete daily calendar, forward-filling, and leading Unavailable dates."""
    records = [
        {"date": date(2021, 1, 1), "base_currency": "INR", "target_currency": "USD", "rate": 0.0136},
        {"date": date(2021, 1, 4), "base_currency": "INR", "target_currency": "USD", "rate": 0.0137},
        {"date": date(2021, 1, 4), "base_currency": "INR", "target_currency": "EUR", "rate": 0.0111},
    ]
    filled = fill_missing_dates(records, "INR", ["USD", "EUR"], date(2021, 1, 1), date(2021, 1, 4))
    enriched = classify_daily_movements(filled)
    by_key = {(r["target_currency"], r["date"]): r for r in enriched}

    # Every currency has one row per calendar day (4 days * 2 currencies = 8)
    assert len(enriched) == 8

    # Filled weekend days keep previous rate and are labeled "Filled" (never Big Move/Notable/Stable)
    for gap_day in (date(2021, 1, 2), date(2021, 1, 3)):
        row = by_key[("USD", gap_day)]
        assert row["rate"] == 0.0136
        assert row["is_filled"] is True
        assert row["classification"] == "Filled"

    # Leading missing EUR days stay rate=None, is_available=False, classification="Unavailable"
    leading = by_key[("EUR", date(2021, 1, 1))]
    assert leading["rate"] is None
    assert leading["is_available"] is False
    assert leading["is_filled"] is False
    assert leading["classification"] == "Unavailable"
    assert by_key[("EUR", date(2021, 1, 4))]["classification"] == "No History"


def test_pct_change_and_classification_boundaries():
    """Verify daily percentage change and 0.5% / 1.0% classification rules."""
    assert abs(calculate_percentage_change(201.0, 200.0) - 0.5) < 1e-9
    assert abs(calculate_percentage_change(198.0, 200.0) - (-1.0)) < 1e-9

    assert classify_movement(None, is_filled=False, is_available=True) == "No History"
    assert classify_movement(0.49, is_filled=False, is_available=True) == "Stable"
    assert classify_movement(0.5, is_filled=False, is_available=True) == "Notable"
    assert classify_movement(-0.99, is_filled=False, is_available=True) == "Notable"
    assert classify_movement(1.0, is_filled=False, is_available=True) == "Big Move"
    assert classify_movement(-1.0, is_filled=False, is_available=True) == "Big Move"
    assert classify_movement(0.0, is_filled=True, is_available=True) == "Filled"

    # End-to-end transform_exchange_rates sorting & classification check
    raw = [
        {
            "base": "INR",
            "rates": {
                "2021-01-01": {"USD": 200.0},
                "2021-01-03": {"USD": 201.0},  # +0.5% -> Notable (after Jan 2 Filled)
                "2021-01-04": {"USD": 198.99},  # -1.0% -> Big Move
            },
        }
    ]
    rows, rejected = transform_exchange_rates(
        raw,
        {"base_currency": "INR", "targets": ["USD"], "start_date": date(2021, 1, 1), "end_date": date(2021, 1, 4)},
    )
    assert rejected == []
    assert [r["classification"] for r in sort_records(rows)] == ["No History", "Filled", "Notable", "Big Move"]


# ---------------------------------------------------------------------------
# 4. ExchangeRate Domain Model
# ---------------------------------------------------------------------------


def test_exchange_rate_model():
    """Verify ExchangeRate validation, @property, inverse, __eq__, from_api, pct_change, __repr__."""
    fx = ExchangeRate("2024-01-10", "usd", 0.0125)
    assert fx.date == date(2024, 1, 10)
    assert fx.currency == "USD"
    assert fx.rate == 0.0125
    assert abs(fx.inverse - 80.0) < 1e-9
    assert "2024-01-10" in repr(fx) and "USD" in repr(fx)

    # Zero or negative rate raises ValueError
    for bad_rate in (0, -0.5, True, "0.01"):
        caught = False
        try:
            ExchangeRate(date(2024, 1, 10), "USD", bad_rate)
        except ValueError:
            caught = True
        assert caught

    # Value equality, from_api(), and pct_change()
    assert fx == ExchangeRate.from_api(date(2024, 1, 10), "USD", 0.0125)
    assert fx != ExchangeRate(date(2024, 1, 11), "USD", 0.0125)
    assert abs(ExchangeRate.pct_change(200.0, 202.0) - 1.0) < 1e-9


# ---------------------------------------------------------------------------
# 5. Data Loading & Idempotent Storage
# ---------------------------------------------------------------------------


def test_save_csv_json_rejected_and_idempotency():
    """Verify CSV/JSON outputs, separate rejected JSON, and no duplicates on rerun."""
    records = [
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
    ]
    rejected = [{"date": date(2021, 1, 1), "rate": math.nan, "reason": "Invalid rate"}]

    with tempfile.TemporaryDirectory() as tmp_dir:
        config = _make_test_config(tmp_dir)
        summary = save_outputs(records, config, rejected_records=rejected)

        assert summary["processed_count"] == 2
        assert summary["rejected_count"] == 1

        with open(summary["csv_path"], "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            assert tuple(reader.fieldnames) == PROCESSED_COLUMNS
            csv_rows = list(reader)
        assert csv_rows[0]["rate"] == ""
        assert abs(float(csv_rows[1]["inverse_rate"]) - 80.0) < 1e-9

        with open(summary["json_path"], "r", encoding="utf-8") as f:
            json_rows = json.load(f)
        assert json_rows[0]["rate"] is None
        assert json_rows[1]["date"] == "2021-01-01"

        with open(summary["rejected_path"], "r", encoding="utf-8") as f:
            saved_rejected = json.load(f)
        assert saved_rejected[0]["reason"] == "Invalid rate"
        assert saved_rejected[0]["rate"] == "nan"

        # Rerun with duplicate input writes exact same 2 rows without duplicating
        dup_input = records + [dict(records[1])]
        assert save_processed_csv(dup_input, summary["csv_path"]) == 2
        assert save_processed_json(dup_input, summary["json_path"]) == 2


# ---------------------------------------------------------------------------
# 6. Pipeline Architecture, Metrics & Rejected-Record Integration
# ---------------------------------------------------------------------------


def test_pipeline_oop_and_chaining():
    """Verify abstract base classes, dependency injection checks, and ChainedTransformer."""
    for abc_cls in (BaseExtractor, BaseTransformer, BaseLoader):
        caught = False
        try:
            abc_cls()
        except TypeError:
            caught = True
        assert caught

    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg = _make_test_config(tmp_dir)
        ext = FrankfurterExtractor(cfg)
        tr = ExchangeRateTransformer(cfg)
        ld = ExchangeRateLoader(cfg)

        caught_type = False
        try:
            DataPipeline("bad-extractor", tr, ld)
        except TypeError:
            caught_type = True
        assert caught_type

        class AddTag(BaseTransformer):
            def __init__(self, tag):
                self.tag = tag

            def transform(self, data):
                return list(data) + [self.tag]

        chained = ChainedTransformer([AddTag("step1"), AddTag("step2")])
        assert chained.transform(["raw"]) == ["raw", "step1", "step2"]


def test_pipeline_run_metrics_and_context_manager():
    """Verify DataPipeline context manager, success status, loaded_count > 0, and private __metrics."""

    class FakeExtractor(BaseExtractor):
        def extract(self):
            return [{"base": "INR", "rates": {"2021-01-01": {"USD": 0.0136}, "2021-01-03": {"USD": 0.0138}}}]

    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg = _make_test_config(tmp_dir, targets=["USD"], start=date(2021, 1, 1), end=date(2021, 1, 3))
        with DataPipeline(
            FakeExtractor(),
            ChainedTransformer([ExchangeRateTransformer(cfg)]),
            ExchangeRateLoader(cfg),
        ) as pipeline:
            assert pipeline.get_metrics()["status"] == "pending"
            summary = pipeline.run()

        assert summary["status"] == "success"
        assert summary["extracted_count"] == 2
        assert summary["valid_count"] == 3
        assert summary["filled_count"] == 1
        assert summary["loaded_count"] == 3

        # Returned metrics are a copy and __metrics is private
        metrics_copy = pipeline.get_metrics()
        metrics_copy["status"] = "changed"
        assert pipeline.get_metrics()["status"] == "success"

        blocked = False
        try:
            _ = pipeline.__metrics
        except AttributeError:
            blocked = True
        assert blocked


def test_pipeline_mixed_and_all_rejected_records():
    """Verify mixed valid/invalid payloads quarantine bad rows and all-invalid fails cleanly."""
    catalog = {"INR": "Indian Rupee", "USD": "US Dollar", "EUR": "Euro"}
    mixed_rates = {
        "base": "INR",
        "rates": {
            "2021-01-01": {"USD": 0.0136, "EUR": -0.01, "XYZ": 0.5},
            "2021-99-99": {"USD": 0.0137},
        },
    }

    def fake_get(url, params=None, timeout=10):
        if url.endswith("/currencies"):
            return FakeResponse(200, catalog)
        return FakeResponse(200, mixed_rates)

    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg = _make_test_config(tmp_dir, targets=["USD", "EUR"], start=date(2021, 1, 1), end=date(2021, 1, 2))
        pipeline = DataPipeline(
            FrankfurterExtractor(cfg, request_func=fake_get, polite_delay=0),
            ExchangeRateTransformer(cfg),
            ExchangeRateLoader(cfg),
        )
        summary = pipeline.run()
        assert summary["status"] == "success"
        assert summary["rejected_count"] == 3
        assert summary["loaded_count"] == 4  # 2 days * 2 currencies

        with open(summary["load_summary"]["rejected_path"], "r", encoding="utf-8") as f:
            assert len(json.load(f)) == 3

    # All-invalid payload raises DataValidationError and saves rejected_records.json only
    class AllBadExtractor(BaseExtractor):
        def extract(self):
            return [{"base": "INR", "rates": {"2021-01-01": {"USD": -1.0}, "2021-13-45": {"USD": 0.01}}}]

    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg = _make_test_config(tmp_dir, targets=["USD"], start=date(2021, 1, 1), end=date(2021, 1, 2))
        bad_pipeline = DataPipeline(AllBadExtractor(), ExchangeRateTransformer(cfg), ExchangeRateLoader(cfg))
        caught = False
        try:
            bad_pipeline.run()
        except DataValidationError:
            caught = True
        assert caught
        assert bad_pipeline.get_metrics()["status"] == "failed"
        assert bad_pipeline.get_metrics()["loaded_count"] == 0
        assert not os.path.exists(os.path.join(cfg["processed_data_dir"], "exchange_rates.csv"))
        assert os.path.exists(os.path.join(cfg["rejected_data_dir"], "rejected_records.json"))


def test_pipeline_failure_sets_failed_status():
    """Verify pipeline sets status='failed', skips loader, and re-raises on error."""

    class OkExtractor(BaseExtractor):
        def extract(self):
            return [{"dummy": 1}]

    class FailingTransformer(BaseTransformer):
        def transform(self, data):
            raise DataValidationError("boom")

    class UnusedLoader(BaseLoader):
        def load(self, data):
            raise AssertionError("Loader must not run after transformation error.")

    pipeline = DataPipeline(OkExtractor(), FailingTransformer(), UnusedLoader())
    caught = False
    try:
        pipeline.run()
    except DataValidationError as error:
        caught = True
        assert str(error) == "boom"

    assert caught
    assert pipeline.get_metrics()["status"] == "failed"


# ---------------------------------------------------------------------------
# 7. Six Business Analyses & Markdown Report
# ---------------------------------------------------------------------------


def test_business_analyses_and_report_generation():
    """Verify all six analyses, direct USD->JPY caching, empty-data safety, and report.md output."""
    dataset = [
        {"date": date(2021, 1, 1), "target_currency": "JPY", "rate": None, "is_filled": False, "is_available": False, "pct_change": None, "classification": "Unavailable"},
        {"date": date(2021, 1, 1), "target_currency": "USD", "rate": 0.0100, "is_filled": False, "is_available": True, "pct_change": None, "classification": "No History"},
        {"date": date(2021, 1, 2), "target_currency": "USD", "rate": 0.0100, "is_filled": True, "is_available": True, "pct_change": None, "classification": "Filled"},
        {"date": date(2021, 1, 4), "target_currency": "USD", "rate": 0.0090, "is_filled": False, "is_available": True, "pct_change": -10.0, "classification": "Big Move"},
        {"date": date(2021, 1, 4), "target_currency": "JPY", "rate": 1.5000, "is_filled": False, "is_available": True, "pct_change": None, "classification": "No History"},
        {"date": date(2022, 2, 10), "target_currency": "USD", "rate": 0.0108, "is_filled": False, "is_available": True, "pct_change": 20.0, "classification": "Big Move"},
        {"date": date(2022, 2, 15), "target_currency": "USD", "rate": 0.0120, "is_filled": False, "is_available": True, "pct_change": 11.11, "classification": "Big Move"},
    ]

    # Analysis 1: USD strengthened +20% (0.0100 -> 0.0120); JPY has only 1 real obs
    inr = analyze_inr_movement(dataset)
    assert inr["ranked"][0]["target_currency"] == "USD"
    assert inr["ranked"][0]["direction"] == "Strengthened"
    assert abs(inr["ranked"][0]["pct_change"] - 20.0) < 1e-9
    assert inr["insufficient"][0]["target_currency"] == "JPY"

    # Analysis 2: USD is most volatile; JPY has insufficient observations
    vol = analyze_volatility(dataset)
    assert vol["most_volatile"] == "USD"

    # Analysis 3: Big Moves per year
    bm = analyze_big_moves_per_year(dataset)
    assert bm["counts_by_currency"]["USD"][2021] == 1
    assert bm["counts_by_currency"]["USD"][2022] == 2

    # Analysis 4: Best & worst USD conversion in 2022-02 (100000 * 0.0120 vs 0.0108)
    conv = analyze_best_usd_conversion(dataset, end_date=date(2022, 2, 28))
    feb = conv["months"][-1]
    assert len(conv["months"]) == 12
    assert abs(feb["best_usd"] - 1200.0) < 1e-9
    assert abs(feb["worst_usd"] - 1080.0) < 1e-9

    # Analysis 5: USD->JPY cross-rate comparison on exact date 2021-01-04
    direct_payload = {"base": "USD", "date": "2021-01-04", "rates": {"JPY": 166.0}}
    cr = analyze_usd_jpy_cross_rate(dataset, direct_payload)
    assert cr["status"] == "ok"
    assert abs(cr["derived_rate"] - (1.5000 / 0.0090)) < 1e-9

    # Analysis 6: Gap-filling stats (7 total: 5 real, 1 filled, 1 unavailable)
    gf = analyze_gap_filling(dataset)
    assert gf["total_records"] == 7
    assert gf["real_records"] == 5
    assert gf["filled_records"] == 1
    assert gf["unavailable_records"] == 1

    # Direct USD->JPY caching, report.md generation, and empty-dataset safety
    with tempfile.TemporaryDirectory() as tmp_dir:
        cfg = _make_test_config(tmp_dir, targets=["USD", "JPY"], start=date(2021, 1, 1), end=date(2022, 2, 28))
        api_calls = []

        def fake_cross_get(url, params=None, timeout=10):
            api_calls.append(url)
            return FakeResponse(200, direct_payload)

        fetched = fetch_direct_usd_jpy_rate(cfg, request_func=fake_cross_get)
        cached = fetch_direct_usd_jpy_rate(cfg, request_func=fake_cross_get)
        assert fetched == cached and len(api_calls) == 1

        report_path = os.path.join(tmp_dir, "report.md")
        generate_report(dataset, cfg, output_path=report_path, direct_usd_jpy_payload=direct_payload)
        with open(report_path, "r", encoding="utf-8") as f:
            text = f.read()
        assert "INR Strengthening and Weakening" in text
        assert "Gap-Filled Calendar Days Summary" in text

        empty = run_all_analyses([], cfg)
        assert empty["gap_filling"]["total_records"] == 0


def run_all_tests():
    """Run all plain-assert tests sequentially."""
    test_load_and_validate_config()
    test_custom_exceptions()
    test_year_windows()
    test_currency_validation_stops_before_historical_api()
    test_extract_fetches_and_caches_raw_json()
    test_extract_cache_hit_and_bypass()
    test_fetch_retry_backoff_and_429()
    test_flatten_and_filter_records()
    test_validate_deduplicate_and_reject_records()
    test_gap_filling_and_unavailable_leading()
    test_pct_change_and_classification_boundaries()
    test_exchange_rate_model()
    test_save_csv_json_rejected_and_idempotency()
    test_pipeline_oop_and_chaining()
    test_pipeline_run_metrics_and_context_manager()
    test_pipeline_mixed_and_all_rejected_records()
    test_pipeline_failure_sets_failed_status()
    test_business_analyses_and_report_generation()
    print("All 18 simplified tests passed successfully!")


if __name__ == "__main__":
    run_all_tests()
