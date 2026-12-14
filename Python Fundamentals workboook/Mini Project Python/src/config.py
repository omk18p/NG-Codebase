"""
Configuration Management for Currency Exchange Rate Tracker.

Reads settings from the `.env` file using `python-dotenv`, converts values
into clean Python types (lists, booleans, dates, integers), validates them,
and returns an organized dictionary of settings.
"""

import os
from datetime import date, datetime
from dotenv import load_dotenv

# Default values for settings that are optional in `.env`
DEFAULT_API_BASE_URL = "https://api.frankfurter.dev/v1"
DEFAULT_START_DATE = "2021-01-01"
DEFAULT_REQUEST_TIMEOUT = "10"


def parse_targets(raw_targets):
    """Convert a comma-separated string of currency codes into a clean list."""
    if not raw_targets:
        return []

    targets = []
    for item in raw_targets.split(","):
        cleaned_code = item.strip().upper()
        if cleaned_code and cleaned_code not in targets:
            targets.append(cleaned_code)

    return targets


def parse_bool(raw_value):
    """Convert a text flag such as 'true' or 'false' into a Python Boolean."""
    if raw_value is None:
        raise ValueError("Missing Boolean configuration value.")

    normalized = raw_value.strip().lower()
    if normalized in ("true", "1", "yes"):
        return True
    if normalized in ("false", "0", "no"):
        return False

    raise ValueError(f"Invalid Boolean value: '{raw_value}'. Expected 'true' or 'false'.")


def parse_date(raw_date):
    """Parse a YYYY-MM-DD date string into a Python datetime.date object."""
    if not raw_date or not raw_date.strip():
        raise ValueError("Date configuration value cannot be empty.")

    try:
        return datetime.strptime(raw_date.strip(), "%Y-%m-%d").date()
    except ValueError as error:
        raise ValueError(
            f"Invalid date format: '{raw_date}'. Expected YYYY-MM-DD."
        ) from error


def validate_config(config):
    """Validate that required configuration values and date ranges are valid."""
    if not config.get("api_base_url"):
        raise ValueError("Missing required configuration: API_BASE_URL.")

    if not config.get("base_currency"):
        raise ValueError("Missing required configuration: BASE_CURRENCY.")

    if not config.get("targets"):
        raise ValueError("Missing required configuration: TARGETS must include at least one currency.")

    if not isinstance(config.get("use_cache"), bool):
        raise ValueError("Invalid configuration: USE_CACHE must be a Boolean.")

    timeout = config.get("request_timeout")
    if not isinstance(timeout, int) or timeout <= 0:
        raise ValueError("Invalid configuration: REQUEST_TIMEOUT must be a positive integer.")

    start_date = config.get("start_date")
    end_date = config.get("end_date")
    if start_date > end_date:
        raise ValueError(
            f"Invalid date range: start_date ({start_date}) cannot be after end_date ({end_date})."
        )


def load_config(env_path=None):
    """Load, parse, validate, and return project configuration from `.env`."""
    # Load variables from `.env` into os.environ (without overwriting existing OS variables)
    load_dotenv(dotenv_path=env_path)

    # Read raw string values from environment variables
    api_base_url = os.getenv("API_BASE_URL", DEFAULT_API_BASE_URL).strip().rstrip("/")
    base_currency = os.getenv("BASE_CURRENCY", "").strip().upper()
    raw_targets = os.getenv("TARGETS", "")
    raw_use_cache = os.getenv("USE_CACHE")
    raw_start_date = os.getenv("START_DATE", DEFAULT_START_DATE)
    raw_timeout = os.getenv("REQUEST_TIMEOUT", DEFAULT_REQUEST_TIMEOUT)

    # Convert strings into structured Python types
    targets = parse_targets(raw_targets)
    use_cache = parse_bool(raw_use_cache)
    start_date = parse_date(raw_start_date)
    end_date = date.today()

    try:
        request_timeout = int(raw_timeout.strip())
    except ValueError as error:
        raise ValueError(
            f"Invalid REQUEST_TIMEOUT value: '{raw_timeout}'. Expected a positive integer."
        ) from error

    # Organize all configuration settings in a clean dictionary
    config = {
        "api_base_url": api_base_url,
        "base_currency": base_currency,
        "targets": targets,
        "use_cache": use_cache,
        "start_date": start_date,
        "end_date": end_date,
        "request_timeout": request_timeout,
        "raw_data_dir": os.path.join("data", "raw"),
        "processed_data_dir": os.path.join("data", "processed"),
        "rejected_data_dir": os.path.join("data", "rejected"),
        "log_file": os.path.join("logs", "pipeline.log"),
    }

    # Verify all required settings and date bounds before returning
    validate_config(config)

    return config
