"""
Data Loading and Storage Module for Currency Exchange Rate Tracker.

Saves normalized exchange-rate records to CSV and JSON inside data/processed/,
and stores invalid/rejected records with reasons separately in data/rejected/.
Uses Core Python file handling, atomic replacement writes, UTF-8 encoding,
and deduplication by (date, base_currency, target_currency).
"""

import csv
import datetime
import io
import json
import logging
import math
import os
import tempfile

from src.exceptions import DataValidationError

logger = logging.getLogger(__name__)

# Consistent column ordering for processed CSV and JSON records
PROCESSED_COLUMNS = (
    "date",
    "base_currency",
    "target_currency",
    "rate",
    "inverse_rate",
    "is_filled",
    "is_available",
    "pct_change",
    "classification",
)

PROCESSED_CSV_FILENAME = "exchange_rates.csv"
PROCESSED_JSON_FILENAME = "exchange_rates.json"
REJECTED_JSON_FILENAME = "rejected_records.json"


def _format_iso_date(value):
    """Format a datetime.date or YYYY-MM-DD string consistently as YYYY-MM-DD."""
    if isinstance(value, datetime.date) and not isinstance(value, datetime.datetime):
        return value.isoformat()

    if isinstance(value, str) and len(value) == 10:
        try:
            parsed = datetime.datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError as error:
            raise DataValidationError(
                f"Invalid date '{value}' in record: expected YYYY-MM-DD."
            ) from error
        if parsed.strftime("%Y-%m-%d") == value:
            return value

    raise DataValidationError(
        f"Invalid date '{value}' in record: expected datetime.date or YYYY-MM-DD string."
    )


def _validate_optional_number(value, field_name):
    """Validate an optional numeric field (allowing None, rejecting bool/NaN/inf)."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DataValidationError(f"Invalid numeric field '{field_name}': {value!r}.")
    numeric_value = float(value)
    if not math.isfinite(numeric_value):
        raise DataValidationError(f"Non-finite number in field '{field_name}': {value!r}.")
    return numeric_value


def _normalize_processed_record(record):
    """Validate and normalize one processed record dictionary into the storage schema."""
    if not isinstance(record, dict):
        raise DataValidationError("Processed record must be a dictionary.")

    for required_field in ("date", "base_currency", "target_currency"):
        if required_field not in record:
            raise DataValidationError(f"Processed record missing required field '{required_field}'.")

    date_str = _format_iso_date(record["date"])

    base_currency = record["base_currency"]
    target_currency = record["target_currency"]
    if not isinstance(base_currency, str) or not base_currency.strip():
        raise DataValidationError("Processed record has invalid 'base_currency'.")
    if not isinstance(target_currency, str) or not target_currency.strip():
        raise DataValidationError("Processed record has invalid 'target_currency'.")

    rate = _validate_optional_number(record.get("rate"), "rate")
    if rate is not None and rate <= 0:
        raise DataValidationError(f"Processed record rate must be positive; got {rate}.")

    inverse_rate = (1.0 / rate) if rate is not None else None
    if inverse_rate is not None and not math.isfinite(inverse_rate):
        raise DataValidationError(f"Calculated 'inverse_rate' is not finite for rate {rate}.")

    is_filled = record.get("is_filled", False)
    is_available = record.get("is_available", rate is not None)
    if not isinstance(is_filled, bool) or not isinstance(is_available, bool):
        raise DataValidationError("'is_filled' and 'is_available' must be Booleans.")
    if rate is None and (is_available or is_filled):
        raise DataValidationError("Unavailable record (rate=None) cannot have is_available or is_filled True.")
    if rate is not None and not is_available:
        raise DataValidationError("Available record must have is_available=True.")

    pct_change = _validate_optional_number(record.get("pct_change"), "pct_change")

    classification = record.get("classification", "")
    if not isinstance(classification, str) or not classification.strip():
        raise DataValidationError("Processed record must include a non-empty 'classification'.")

    return {
        "date": date_str,
        "base_currency": base_currency.strip().upper(),
        "target_currency": target_currency.strip().upper(),
        "rate": rate,
        "inverse_rate": inverse_rate,
        "is_filled": is_filled,
        "is_available": is_available,
        "pct_change": pct_change,
        "classification": classification.strip(),
    }


def prepare_processed_records(records):
    """
    Validate, deduplicate, and sort processed records for idempotent storage.

    Logical key: (date, base_currency, target_currency).
    Identical duplicates are ignored; conflicting duplicates raise DataValidationError.
    """
    if not isinstance(records, (list, tuple)):
        raise DataValidationError("Processed records collection must be a list or tuple.")

    seen_by_key = {}
    unique_records = []

    for raw_record in records:
        normalized = _normalize_processed_record(raw_record)
        key = (
            normalized["date"],
            normalized["base_currency"],
            normalized["target_currency"],
        )

        if key not in seen_by_key:
            seen_by_key[key] = normalized
            unique_records.append(normalized)
        elif seen_by_key[key] != normalized:
            raise DataValidationError(
                f"Conflicting duplicate processed record for {key}: "
                f"{seen_by_key[key]} vs {normalized}."
            )
        else:
            logger.debug("Ignored identical duplicate processed record for %s.", key)

    return sorted(unique_records, key=lambda row: (row["date"], row["target_currency"]))


def _atomic_write_text(output_path, text_content, newline=None):
    """
    Write text content safely to a temporary file and atomically replace output_path.

    Ensures parent directories exist and cleans up temporary files if writing fails.
    """
    if not isinstance(output_path, str) or not output_path.strip():
        raise ValueError("output_path must be a non-empty file path string.")

    directory = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(directory, exist_ok=True)

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline=newline,
            dir=directory,
            prefix=".tmp_",
            suffix=".part",
            delete=False,
        ) as temp_file:
            temp_path = temp_file.name
            temp_file.write(text_content)
            temp_file.flush()

        os.replace(temp_path, output_path)
        temp_path = None
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


def save_processed_csv(records, output_path):
    """
    Save processed exchange-rate records to CSV using csv.DictWriter (UTF-8).

    Returns the number of unique rows written.
    """
    prepared = prepare_processed_records(records)

    csv_buffer = io.StringIO()
    writer = csv.DictWriter(csv_buffer, fieldnames=PROCESSED_COLUMNS)
    writer.writeheader()
    for row in prepared:
        csv_row = {}
        for column in PROCESSED_COLUMNS:
            value = row[column]
            csv_row[column] = "" if value is None else value
        writer.writerow(csv_row)

    _atomic_write_text(output_path, csv_buffer.getvalue(), newline="")
    logger.info("Saved %d processed records to CSV: %s", len(prepared), output_path)
    return len(prepared)


def save_processed_json(records, output_path):
    """
    Save processed exchange-rate records to indented standard JSON (UTF-8).

    Returns the number of unique rows written.
    """
    prepared = prepare_processed_records(records)
    json_text = json.dumps(prepared, indent=2, allow_nan=False)
    _atomic_write_text(output_path, json_text)
    logger.info("Saved %d processed records to JSON: %s", len(prepared), output_path)
    return len(prepared)


def _make_json_safe(value):
    """Convert dates and non-finite floats in rejected payloads into safe JSON values."""
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        safe_dict = {}
        for key, item in value.items():
            safe_dict[str(key)] = _make_json_safe(item)
        return safe_dict
    if isinstance(value, (list, tuple)):
        return [_make_json_safe(item) for item in value]
    return value


def save_rejected_records(rejected_records, output_path):
    """
    Save rejected records and their rejection reasons to JSON in data/rejected/.

    Preserves original rejected record data and requires a non-empty 'reason' per item.
    Returns the number of rejected records written.
    """
    if not isinstance(rejected_records, (list, tuple)):
        raise DataValidationError("rejected_records must be a list or tuple.")

    sanitized = []
    for entry in rejected_records:
        if not isinstance(entry, dict):
            raise DataValidationError("Each rejected entry must be a dictionary.")

        reason = entry.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise DataValidationError(
                "Each rejected record must include a non-empty 'reason' field."
            )

        safe_entry = _make_json_safe(entry)
        sanitized.append(safe_entry)

    json_text = json.dumps(sanitized, indent=2, allow_nan=False)
    _atomic_write_text(output_path, json_text)
    logger.info("Saved %d rejected records to JSON: %s", len(sanitized), output_path)
    return len(sanitized)


def save_outputs(processed_records, config, rejected_records=None):
    """
    Save processed CSV/JSON and optional rejected JSON using configured directories.

    Returns a summary dictionary with output paths and written row counts.
    """
    processed_dir = config["processed_data_dir"]
    rejected_dir = config["rejected_data_dir"]

    csv_path = os.path.join(processed_dir, PROCESSED_CSV_FILENAME)
    json_path = os.path.join(processed_dir, PROCESSED_JSON_FILENAME)
    rejected_path = os.path.join(rejected_dir, REJECTED_JSON_FILENAME)

    csv_count = save_processed_csv(processed_records, csv_path)
    json_count = save_processed_json(processed_records, json_path)

    rejected_count = 0
    if rejected_records is not None:
        rejected_count = save_rejected_records(rejected_records, rejected_path)

    return {
        "csv_path": csv_path,
        "json_path": json_path,
        "rejected_path": rejected_path if rejected_records is not None else None,
        "processed_count": csv_count,
        "json_count": json_count,
        "rejected_count": rejected_count,
    }
