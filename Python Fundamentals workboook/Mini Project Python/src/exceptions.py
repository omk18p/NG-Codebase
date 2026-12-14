"""
Custom Exceptions for Currency Exchange Rate Tracker.

These simple exception classes allow different stages of the pipeline
(API validation, extraction, and data validation) to report clear errors.
"""


class UnknownCurrencyError(Exception):
    """Raised when a requested currency code is invalid or unsupported by the API."""


class APIExtractionError(Exception):
    """Raised when fetching data from the Frankfurter API fails after retries or due to a 4xx error."""


class DataValidationError(Exception):
    """Raised when extracted exchange rate data fails required validation checks."""
