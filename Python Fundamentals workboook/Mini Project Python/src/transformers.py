"""
Data Transformation Module for Currency Exchange Rate Tracker.

Flattens raw nested Frankfurter API payloads into daily records, validates
fields and duplicates, filters the requested date range, builds a complete
daily calendar with forward-filling (preserving leading unavailable dates),
calculates real trading-day percentage changes, and classifies movements.
"""

import logging
import math
from datetime import date, datetime, timedelta

from src.exceptions import DataValidationError

logger = logging.getLogger(__name__)

# Classification thresholds based on absolute daily percentage change
BIG_MOVE_THRESHOLD = 1.0
NOTABLE_THRESHOLD = 0.5
TOLERANCE = 1e-9


def parse_iso_date(date_value):
    """Parse a strict YYYY-MM-DD date string or return an existing datetime.date."""
    if isinstance(date_value, date) and not isinstance(date_value, datetime):
        return date_value

    if not isinstance(date_value, str) or len(date_value) != 10:
        raise DataValidationError(
            f"Invalid date value '{date_value}': expected YYYY-MM-DD."
        )

    try:
        parsed = datetime.strptime(date_value, "%Y-%m-%d").date()
    except ValueError as error:
        raise DataValidationError(
            f"Invalid date value '{date_value}': expected YYYY-MM-DD."
        ) from error

    if parsed.strftime("%Y-%m-%d") != date_value:
        raise DataValidationError(
            f"Invalid date format '{date_value}': expected YYYY-MM-DD."
        )

    return parsed


def flatten_payload_with_rejections(raw_payload):
    """
    Flatten one nested Frankfurter JSON dictionary into (flat_records, rejected_records).

    Record-level errors (invalid date keys, non-dict date entries, invalid currency keys)
    are captured with rejection reasons instead of aborting valid records.
    Top-level structural errors still raise DataValidationError.
    """
    if not isinstance(raw_payload, dict):
        raise DataValidationError("Raw API payload must be a dictionary.")

    base_currency = raw_payload.get("base")
    if not isinstance(base_currency, str) or not base_currency.strip():
        raise DataValidationError("Raw API payload is missing a valid 'base' currency.")

    rates_by_date = raw_payload.get("rates")
    if not isinstance(rates_by_date, dict):
        raise DataValidationError("Raw API payload is missing a 'rates' dictionary.")

    cleaned_base = base_currency.strip().upper()
    records = []
    rejected = []

    for date_key, daily_rates in rates_by_date.items():
        try:
            parsed_date = parse_iso_date(date_key)
        except DataValidationError as error:
            rejected.append(
                {
                    "date": date_key,
                    "base_currency": cleaned_base,
                    "rates": daily_rates,
                    "reason": str(error),
                }
            )
            continue

        if not isinstance(daily_rates, dict):
            rejected.append(
                {
                    "date": parsed_date,
                    "base_currency": cleaned_base,
                    "rates": daily_rates,
                    "reason": f"Rates entry for '{date_key}' must be a dictionary.",
                }
            )
            continue

        for currency_code, rate_value in daily_rates.items():
            if not isinstance(currency_code, str) or not currency_code.strip():
                rejected.append(
                    {
                        "date": parsed_date,
                        "base_currency": cleaned_base,
                        "target_currency": currency_code,
                        "rate": rate_value,
                        "reason": f"Invalid target currency code '{currency_code}' on '{date_key}'.",
                    }
                )
                continue

            records.append(
                {
                    "date": parsed_date,
                    "base_currency": cleaned_base,
                    "target_currency": currency_code.strip().upper(),
                    "rate": rate_value,
                }
            )

    return records, rejected


def flatten_payload(raw_payload):
    """
    Flatten one nested Frankfurter JSON dictionary into a list of daily records.

    Preserves the original raw_payload dictionary without modification.
    Raises DataValidationError if any entry is invalid.
    """
    records, rejected = flatten_payload_with_rejections(raw_payload)
    if rejected:
        raise DataValidationError(rejected[0]["reason"])
    return records


def flatten_api_responses_with_rejections(raw_payloads):
    """Flatten raw yearly JSON payloads into (flat_records, rejected_records)."""
    if not isinstance(raw_payloads, list):
        raise DataValidationError("Expected a list of raw API payload dictionaries.")

    all_records = []
    all_rejected = []
    for payload in raw_payloads:
        records, rejected = flatten_payload_with_rejections(payload)
        all_records.extend(records)
        all_rejected.extend(rejected)

    return all_records, all_rejected


def flatten_api_responses(raw_payloads):
    """Flatten a list of raw yearly API JSON payloads into daily records."""
    all_records, all_rejected = flatten_api_responses_with_rejections(raw_payloads)
    if all_rejected:
        raise DataValidationError(all_rejected[0]["reason"])
    return all_records


def validate_record(record, expected_base_currency, allowed_targets):
    """
    Validate a single flattened exchange-rate record and return a normalized copy.

    Raises DataValidationError if any field is missing or invalid.
    """
    if not isinstance(record, dict):
        raise DataValidationError("Exchange rate record must be a dictionary.")

    required_fields = ("date", "base_currency", "target_currency", "rate")
    for field in required_fields:
        if field not in record:
            raise DataValidationError(f"Missing required field '{field}' in record.")

    parsed_date = parse_iso_date(record["date"])

    base_currency = record["base_currency"]
    if not isinstance(base_currency, str) or not base_currency.strip():
        raise DataValidationError("base_currency must be a non-empty string.")
    normalized_base = base_currency.strip().upper()
    if normalized_base != expected_base_currency.strip().upper():
        raise DataValidationError(
            f"Unexpected base_currency '{normalized_base}'; expected '{expected_base_currency}'."
        )

    target_currency = record["target_currency"]
    if not isinstance(target_currency, str) or not target_currency.strip():
        raise DataValidationError("target_currency must be a non-empty string.")
    normalized_target = target_currency.strip().upper()
    if normalized_target not in allowed_targets:
        raise DataValidationError(
            f"Invalid or unconfigured target_currency '{normalized_target}'."
        )

    rate = record["rate"]
    if (
        isinstance(rate, bool)
        or not isinstance(rate, (int, float))
        or not math.isfinite(rate)
        or rate <= 0
    ):
        raise DataValidationError(
            f"Invalid rate '{rate}' for {normalized_target} on {parsed_date}: "
            "must be a finite positive number (not Boolean)."
        )

    return {
        "date": parsed_date,
        "base_currency": normalized_base,
        "target_currency": normalized_target,
        "rate": float(rate),
    }


def validate_records_with_rejections(records, base_currency, targets):
    """
    Validate flattened records, returning (valid_records, rejected_records).

    Only DataValidationError is caught per record so unexpected programming errors
    continue to propagate.
    """
    allowed_targets = {code.strip().upper() for code in targets}
    validated = []
    rejected = []

    for record in records:
        try:
            validated.append(validate_record(record, base_currency, allowed_targets))
        except DataValidationError as error:
            if isinstance(record, dict):
                rejected_entry = dict(record)
            else:
                rejected_entry = {"record": record}
            rejected_entry["reason"] = str(error)
            rejected.append(rejected_entry)
            logger.warning("Rejected invalid record: %s", error)

    return validated, rejected


def validate_records(records, base_currency, targets):
    """Validate all flattened records against configured base and target currencies."""
    validated, rejected = validate_records_with_rejections(records, base_currency, targets)
    if rejected:
        raise DataValidationError(rejected[0]["reason"])
    return validated


def filter_by_date_range(records, start_date, end_date):
    """Keep only records whose date falls within [start_date, end_date] inclusive."""
    if start_date > end_date:
        raise DataValidationError(
            f"Invalid date range: start_date ({start_date}) is after end_date ({end_date})."
        )

    filtered = []
    for record in records:
        record_date = record["date"]
        if start_date <= record_date <= end_date:
            filtered.append(dict(record))

    return filtered


def deduplicate_records(records):
    """
    Remove identical duplicate records and raise DataValidationError on conflicting rates.

    Duplicate identity is defined by (date, base_currency, target_currency).
    """
    seen_rates = {}
    unique_records = []

    for record in records:
        key = (record["date"], record["base_currency"], record["target_currency"])
        rate = record["rate"]

        if key not in seen_rates:
            seen_rates[key] = rate
            unique_records.append(dict(record))
        elif seen_rates[key] != rate:
            raise DataValidationError(
                f"Conflicting duplicate rates for {record['target_currency']} on "
                f"{record['date']}: {seen_rates[key]} vs {rate}."
            )
        else:
            logger.debug(
                "Ignored identical duplicate record for %s on %s.",
                record["target_currency"],
                record["date"],
            )

    return unique_records


def build_calendar_dates(start_date, end_date):
    """Build an inclusive list of every calendar datetime.date from start_date to end_date."""
    if start_date > end_date:
        raise DataValidationError(
            f"Invalid date range: start_date ({start_date}) is after end_date ({end_date})."
        )

    dates = []
    current_date = start_date
    while current_date <= end_date:
        dates.append(current_date)
        current_date = current_date + timedelta(days=1)

    return dates


def fill_missing_dates(records, base_currency, targets, start_date, end_date):
    """
    Generate a full daily calendar for each target currency and forward-fill missing dates.

    Leading missing dates with no previous observation remain rate=None with
    is_available=False and is_filled=False (since no prior rate was copied forward).
    """
    observed_lookup = {}
    for currency in targets:
        observed_lookup[currency] = {}

    for record in records:
        currency = record["target_currency"]
        if currency in observed_lookup:
            observed_lookup[currency][record["date"]] = record["rate"]

    calendar_dates = build_calendar_dates(start_date, end_date)
    filled_records = []

    for currency in targets:
        last_real_rate = None
        currency_observations = observed_lookup[currency]

        for cal_date in calendar_dates:
            if cal_date in currency_observations:
                rate = currency_observations[cal_date]
                last_real_rate = rate
                filled_records.append(
                    {
                        "date": cal_date,
                        "base_currency": base_currency,
                        "target_currency": currency,
                        "rate": rate,
                        "is_filled": False,
                        "is_available": True,
                    }
                )
            elif last_real_rate is not None:
                filled_records.append(
                    {
                        "date": cal_date,
                        "base_currency": base_currency,
                        "target_currency": currency,
                        "rate": last_real_rate,
                        "is_filled": True,
                        "is_available": True,
                    }
                )
            else:
                # Leading missing date before any real observation: never invent a rate,
                # and keep is_filled=False because no previous rate was copied forward
                filled_records.append(
                    {
                        "date": cal_date,
                        "base_currency": base_currency,
                        "target_currency": currency,
                        "rate": None,
                        "is_filled": False,
                        "is_available": False,
                    }
                )

    return filled_records


def calculate_percentage_change(current_rate, previous_real_rate):
    """Compute signed daily percentage change from previous_real_rate to current_rate."""
    return ((current_rate - previous_real_rate) / previous_real_rate) * 100


def classify_movement(pct_change, is_filled, is_available=True):
    """Classify a daily currency record into Big Move, Notable, Stable, No History, Filled, or Unavailable."""
    if not is_available:
        return "Unavailable"

    if is_filled:
        return "Filled"

    if pct_change is None:
        return "No History"

    abs_change = abs(pct_change)
    if abs_change >= BIG_MOVE_THRESHOLD - TOLERANCE:
        return "Big Move"
    if abs_change >= NOTABLE_THRESHOLD - TOLERANCE:
        return "Notable"
    return "Stable"


def classify_daily_movements(records):
    """
    Calculate daily percentage changes against previous REAL observations and classify rows.

    Processes each target_currency chronologically so previous_real_rate is tracked
    independently per currency and never updated on filled or unavailable dates.
    """
    grouped_by_currency = {}
    for record in records:
        currency = record["target_currency"]
        if currency not in grouped_by_currency:
            grouped_by_currency[currency] = []
        grouped_by_currency[currency].append(record)

    enriched_records = []

    for currency, currency_rows in grouped_by_currency.items():
        ordered_rows = sorted(currency_rows, key=lambda row: row["date"])
        previous_real_rate = None

        for row in ordered_rows:
            enriched = dict(row)
            is_available = enriched.get("is_available", enriched.get("rate") is not None)
            is_filled = enriched.get("is_filled", False)

            if not is_available or enriched.get("rate") is None:
                enriched["pct_change"] = None
                enriched["classification"] = "Unavailable"
            elif is_filled:
                enriched["pct_change"] = None
                enriched["classification"] = "Filled"
            else:
                if previous_real_rate is None:
                    enriched["pct_change"] = None
                    enriched["classification"] = "No History"
                else:
                    pct_change = calculate_percentage_change(
                        enriched["rate"], previous_real_rate
                    )
                    enriched["pct_change"] = pct_change
                    enriched["classification"] = classify_movement(
                        pct_change, is_filled=False, is_available=True
                    )

                # Update previous_real_rate ONLY on real trading-day observations
                previous_real_rate = enriched["rate"]

            enriched_records.append(enriched)

    return enriched_records


def sort_records(records):
    """Sort processed records ascending by date, then ascending by target_currency."""
    return sorted(
        records,
        key=lambda record: (record["date"], record["target_currency"]),
    )


def transform_exchange_rates_with_rejections(raw_payloads, config):
    """
    Transform raw yearly API payloads while quarantining invalid records with reasons.

    Returns (transformed_records, rejected_records).
    If all records are invalid (no valid in-range observations remain), returns
    ([], rejected_records) without inventing calendar gap-filled rows.
    """
    flat_records, flatten_rejected = flatten_api_responses_with_rejections(raw_payloads)
    validated_records, validation_rejected = validate_records_with_rejections(
        flat_records,
        base_currency=config["base_currency"],
        targets=config["targets"],
    )
    all_rejected = flatten_rejected + validation_rejected

    if not validated_records:
        return [], all_rejected

    in_range_records = filter_by_date_range(
        validated_records,
        start_date=config["start_date"],
        end_date=config["end_date"],
    )
    unique_records = deduplicate_records(in_range_records)

    if not unique_records:
        return [], all_rejected

    calendar_records = fill_missing_dates(
        unique_records,
        base_currency=config["base_currency"],
        targets=config["targets"],
        start_date=config["start_date"],
        end_date=config["end_date"],
    )
    classified_records = classify_daily_movements(calendar_records)
    return sort_records(classified_records), all_rejected


def transform_exchange_rates(raw_payloads, config):
    """
    Run the full Part 3 transformation workflow on raw yearly API payloads.

    Returns a sorted list of normalized, gap-filled, and classified daily dictionaries.
    """
    flat_records = flatten_api_responses(raw_payloads)
    validated_records = validate_records(
        flat_records,
        base_currency=config["base_currency"],
        targets=config["targets"],
    )
    in_range_records = filter_by_date_range(
        validated_records,
        start_date=config["start_date"],
        end_date=config["end_date"],
    )
    unique_records = deduplicate_records(in_range_records)
    calendar_records = fill_missing_dates(
        unique_records,
        base_currency=config["base_currency"],
        targets=config["targets"],
        start_date=config["start_date"],
        end_date=config["end_date"],
    )
    classified_records = classify_daily_movements(calendar_records)
    return sort_records(classified_records)
