"""
Domain Models Module for Currency Exchange Rate Tracker.

Defines the ExchangeRate class to encapsulate a single exchange-rate
observation (date, currency, rate) along with validation, inverse
conversion, value equality, and percentage-change calculation.
"""

import datetime
import math


def _parse_rate_date(value):
    """Validate and normalize a date into a datetime.date object."""
    if isinstance(value, datetime.date) and not isinstance(value, datetime.datetime):
        return value

    if isinstance(value, str) and len(value) == 10:
        try:
            parsed = datetime.datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError as error:
            raise ValueError(
                f"Invalid date '{value}': expected a valid YYYY-MM-DD date."
            ) from error
        if parsed.strftime("%Y-%m-%d") == value:
            return parsed

    raise ValueError(
        f"Invalid date '{value}': expected a datetime.date or YYYY-MM-DD string."
    )


def _validate_currency(value):
    """Validate that a currency code is a non-empty string and normalize to uppercase."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Currency must be a non-empty string.")
    return value.strip().upper()


def _validate_rate(value, label="rate"):
    """Validate that a rate is numeric (not Boolean), representable as a finite float, and > 0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(
            f"Invalid {label} '{value}': must be a finite positive number (not Boolean)."
        )

    try:
        numeric_value = float(value)
    except OverflowError as error:
        raise ValueError(
            f"Invalid {label}: numeric value is too large to represent as a float."
        ) from error

    if not math.isfinite(numeric_value) or numeric_value <= 0:
        raise ValueError(
            f"Invalid {label} '{value}': must be a finite positive number (not Boolean)."
        )

    return numeric_value


class ExchangeRate:
    """Domain model representing one exchange rate observation for 1 INR."""

    def __init__(self, date, currency, rate):
        """Initialize a validated ExchangeRate instance."""
        self.date = _parse_rate_date(date)
        self.currency = _validate_currency(currency)
        self.rate = rate

    @property
    def rate(self):
        """Return the exchange rate (foreign currency units per 1 INR)."""
        return self._rate

    @rate.setter
    def rate(self, value):
        """Validate and set the exchange rate, rejecting invalid values with ValueError."""
        self._rate = _validate_rate(value, label="rate")

    @property
    def inverse(self):
        """Return INR required for one unit of the foreign currency (1 / rate)."""
        return 1.0 / self._rate

    def __eq__(self, other):
        """Compare two ExchangeRate objects by date, currency, and rate."""
        if not isinstance(other, ExchangeRate):
            return NotImplemented
        return (
            self.date == other.date
            and self.currency == other.currency
            and self.rate == other.rate
        )

    @classmethod
    def from_api(cls, date, currency, rate):
        """Construct an ExchangeRate instance from API response values."""
        return cls(date=date, currency=currency, rate=rate)

    @staticmethod
    def pct_change(old, new):
        """Calculate percentage change from old rate to new rate after validating both."""
        old_rate = _validate_rate(old, label="old")
        new_rate = _validate_rate(new, label="new")
        return ((new_rate - old_rate) / old_rate) * 100

    def __repr__(self):
        """Return a readable string representation of the ExchangeRate."""
        return (
            f"ExchangeRate(date={self.date.isoformat()!r}, "
            f"currency={self.currency!r}, rate={self.rate})"
        )
