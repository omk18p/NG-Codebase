"""
Pipeline Architecture and Orchestration Module for Currency Exchange Rate Tracker.

Defines abstract ETL interfaces (BaseExtractor, BaseTransformer, BaseLoader),
concrete adapters reusing existing extraction/transformation/loading functions,
ChainedTransformer for sequential transformations, and DataPipeline with
dependency injection, private execution metrics, and context-manager support.
"""

from abc import ABC, abstractmethod
from datetime import datetime
import logging
import os
import time

from src.exceptions import DataValidationError
from src.extractors import extract_historical_rates
from src.loaders import REJECTED_JSON_FILENAME, save_outputs, save_rejected_records
from src.transformers import transform_exchange_rates_with_rejections

logger = logging.getLogger(__name__)


class BaseExtractor(ABC):
    """Abstract base class for data extractors."""

    @abstractmethod
    def extract(self):
        """Extract raw data from a source and return it."""


class BaseTransformer(ABC):
    """Abstract base class for data transformers."""

    @abstractmethod
    def transform(self, data):
        """Transform input data and return the transformed result."""


class BaseLoader(ABC):
    """Abstract base class for data loaders."""

    @abstractmethod
    def load(self, data):
        """Persist transformed data and return a loading summary."""


class FrankfurterExtractor(BaseExtractor):
    """Concrete extractor adapter wrapping extract_historical_rates()."""

    def __init__(self, config, request_func=None, polite_delay=None):
        """Store configuration and optional HTTP request function/delay for testing."""
        self.config = config
        self.request_func = request_func
        self.polite_delay = polite_delay

    def extract(self):
        """Extract raw yearly Frankfurter API JSON payloads using config."""
        if self.polite_delay is not None:
            return extract_historical_rates(
                self.config,
                request_func=self.request_func,
                polite_delay=self.polite_delay,
            )
        return extract_historical_rates(
            self.config,
            request_func=self.request_func,
        )


class ExchangeRateTransformer(BaseTransformer):
    """Concrete transformer adapter wrapping transform_exchange_rates_with_rejections()."""

    def __init__(self, config):
        """Store configuration and initialize rejected records tracking."""
        self.config = config
        self.rejected_records = []

    def transform(self, data):
        """Transform raw yearly API payloads, capturing rejected records with reasons."""
        transformed_records, rejected_records = transform_exchange_rates_with_rejections(
            data,
            self.config,
        )
        self.rejected_records = rejected_records
        return transformed_records


class ExchangeRateLoader(BaseLoader):
    """Concrete loader adapter wrapping save_outputs()."""

    def __init__(self, config, rejected_records=None):
        """Store configuration and optional rejected records list."""
        self.config = config
        self.rejected_records = rejected_records

    def combine_rejected_records(self, rejected_records=None):
        """Combine pre-configured and pipeline-captured rejected records."""
        combined = []
        if self.rejected_records:
            combined.extend(self.rejected_records)
        if rejected_records:
            combined.extend(rejected_records)
        return combined

    def save_rejected_only(self, rejected_records):
        """Persist rejected records without writing processed CSV/JSON outputs."""
        rejected_path = os.path.join(
            self.config["rejected_data_dir"],
            REJECTED_JSON_FILENAME,
        )
        return save_rejected_records(rejected_records, rejected_path)

    def load(self, data, rejected_records=None):
        """Save processed CSV/JSON outputs and rejected JSON records."""
        combined_rejected = self.combine_rejected_records(rejected_records)
        return save_outputs(
            data,
            self.config,
            rejected_records=combined_rejected,
        )


class ChainedTransformer(BaseTransformer):
    """Compose multiple BaseTransformer steps and execute them sequentially."""

    def __init__(self, transformers):
        """Validate and store an ordered sequence of BaseTransformer instances."""
        if not isinstance(transformers, (list, tuple)):
            raise TypeError(
                "transformers must be a list or tuple of BaseTransformer instances."
            )

        for step in transformers:
            if not isinstance(step, BaseTransformer):
                raise TypeError(
                    f"Expected BaseTransformer instance, got {type(step).__name__}."
                )

        self.transformers = list(transformers)

    def transform(self, data):
        """Pass data sequentially through every transformer step."""
        current_data = data
        for step in self.transformers:
            current_data = step.transform(current_data)
        return current_data


def _collect_rejected_records(transformer):
    """Collect rejected records produced by ExchangeRateTransformer (including chained steps)."""
    if isinstance(transformer, ChainedTransformer):
        collected = []
        for step in transformer.transformers:
            collected.extend(_collect_rejected_records(step))
        return collected

    if hasattr(transformer, "rejected_records") and isinstance(
        transformer.rejected_records, (list, tuple)
    ):
        return list(transformer.rejected_records)

    return []


def _count_extracted_records(extracted_data):
    """Count raw exchange-rate entries in extracted payloads (or items for generic lists)."""
    if not isinstance(extracted_data, (list, tuple)):
        return 1 if extracted_data is not None else 0

    total = 0
    for item in extracted_data:
        if isinstance(item, dict) and isinstance(item.get("rates"), dict):
            for daily_rates in item["rates"].values():
                if isinstance(daily_rates, dict):
                    total += len(daily_rates)
                else:
                    total += 1
        else:
            total += 1
    return total


def _count_valid_and_filled(transformed_data):
    """
    Count valid (is_available=True), filled (is_filled=True), and unavailable
    (is_available=False) records in transformed output.

    Filled records count as valid because they hold an available rate;
    unavailable records never count as valid or filled.
    """
    if not isinstance(transformed_data, (list, tuple)):
        return 0, 0, 0

    valid_count = 0
    filled_count = 0
    unavailable_count = 0

    for row in transformed_data:
        if isinstance(row, dict) and ("is_available" in row or "rate" in row):
            is_available = row.get("is_available", row.get("rate") is not None)
        else:
            is_available = True

        if is_available:
            valid_count += 1
            if isinstance(row, dict) and row.get("is_filled") is True:
                filled_count += 1
        else:
            unavailable_count += 1

    return valid_count, filled_count, unavailable_count


def _validate_non_negative_int(value, field_name):
    """Validate that a loader summary count is a non-negative int (not bool/float/str)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(
            f"Invalid loader summary '{field_name}': expected non-negative integer, got {value!r}."
        )
    return value


def _extract_loader_counts(load_summary):
    """Validate loader summary dictionary and return (loaded_count, rejected_count)."""
    if not isinstance(load_summary, dict):
        raise ValueError(
            f"Invalid loader summary: expected dict, got {type(load_summary).__name__}."
        )

    if "processed_count" not in load_summary:
        raise ValueError("Invalid loader summary: missing 'processed_count'.")
    if "rejected_count" not in load_summary:
        raise ValueError("Invalid loader summary: missing 'rejected_count'.")

    loaded_count = _validate_non_negative_int(
        load_summary["processed_count"], "processed_count"
    )
    rejected_count = _validate_non_negative_int(
        load_summary["rejected_count"], "rejected_count"
    )
    return loaded_count, rejected_count


class DataPipeline:
    """Orchestrate extract -> transform -> load using dependency injection and metrics."""

    def __init__(self, extractor, transformer, loader):
        """Validate injected ETL components and initialize private metrics."""
        if not isinstance(extractor, BaseExtractor):
            raise TypeError(
                f"extractor must be a BaseExtractor instance, got {type(extractor).__name__}."
            )
        if not isinstance(transformer, BaseTransformer):
            raise TypeError(
                f"transformer must be a BaseTransformer instance, got {type(transformer).__name__}."
            )
        if not isinstance(loader, BaseLoader):
            raise TypeError(
                f"loader must be a BaseLoader instance, got {type(loader).__name__}."
            )

        self.extractor = extractor
        self.transformer = transformer
        self.loader = loader
        self.__metrics = {
            "status": "pending",
            "start_time": None,
            "end_time": None,
            "duration_seconds": 0.0,
            "extracted_count": 0,
            "valid_count": 0,
            "rejected_count": 0,
            "filled_count": 0,
            "unavailable_count": 0,
            "loaded_count": 0,
        }

    def get_metrics(self):
        """Return a read-only copy of private pipeline execution metrics."""
        return dict(self.__metrics)

    def __enter__(self):
        """Enter the pipeline context manager."""
        logger.debug("Entering DataPipeline context.")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Exit the pipeline context manager cleanly without suppressing exceptions."""
        if exc_type is not None:
            logger.error(
                "Exiting DataPipeline context with exception %s: %s",
                exc_type.__name__,
                exc_val,
            )
        else:
            logger.debug("Exiting DataPipeline context cleanly.")
        return False

    def run(self):
        """Execute the full ETL workflow, track metrics, and return an execution summary."""
        perf_start = time.perf_counter()
        self.__metrics["status"] = "running"
        self.__metrics["start_time"] = datetime.now().isoformat()
        self.__metrics["end_time"] = None
        self.__metrics["duration_seconds"] = 0.0
        self.__metrics["extracted_count"] = 0
        self.__metrics["valid_count"] = 0
        self.__metrics["rejected_count"] = 0
        self.__metrics["filled_count"] = 0
        self.__metrics["unavailable_count"] = 0
        self.__metrics["loaded_count"] = 0

        logger.info("Starting Currency Exchange Rate Tracker pipeline.")

        try:
            # 1. Extract
            raw_data = self.extractor.extract()
            extracted_count = _count_extracted_records(raw_data)
            self.__metrics["extracted_count"] = extracted_count
            logger.info("Extraction finished: %d raw rate entries.", extracted_count)

            # 2. Transform
            transformed_data = self.transformer.transform(raw_data)
            valid_count, filled_count, unavailable_count = _count_valid_and_filled(
                transformed_data
            )
            transformer_rejected = _collect_rejected_records(self.transformer)
            self.__metrics["valid_count"] = valid_count
            self.__metrics["filled_count"] = filled_count
            self.__metrics["unavailable_count"] = unavailable_count
            logger.info(
                "Transformation finished: %d valid (%d forward-filled), %d unavailable, %d rejected.",
                valid_count,
                filled_count,
                unavailable_count,
                len(transformer_rejected),
            )

            # Fail cleanly without false processed load if all records were rejected
            if valid_count == 0 and len(transformer_rejected) > 0:
                if isinstance(self.loader, ExchangeRateLoader):
                    combined_rejected = self.loader.combine_rejected_records(
                        transformer_rejected
                    )
                    self.loader.save_rejected_only(combined_rejected)
                    self.__metrics["rejected_count"] = len(combined_rejected)
                else:
                    self.__metrics["rejected_count"] = len(transformer_rejected)
                self.__metrics["loaded_count"] = 0
                raise DataValidationError(
                    "All extracted records were rejected; no valid records available to load."
                )

            # 3. Load
            if isinstance(self.loader, ExchangeRateLoader):
                load_summary = self.loader.load(
                    transformed_data,
                    rejected_records=transformer_rejected,
                )
            else:
                load_summary = self.loader.load(transformed_data)
            loaded_count, rejected_count = _extract_loader_counts(load_summary)

            self.__metrics["loaded_count"] = loaded_count
            self.__metrics["rejected_count"] = rejected_count
            self.__metrics["status"] = "success"
            logger.info("Loading finished: %d processed records saved.", loaded_count)

        except Exception as error:
            self.__metrics["status"] = "failed"
            logger.error("Pipeline failed: %s", error)
            raise
        finally:
            self.__metrics["end_time"] = datetime.now().isoformat()
            self.__metrics["duration_seconds"] = time.perf_counter() - perf_start

        summary = self.get_metrics()
        summary["load_summary"] = load_summary
        logger.info(
            "Pipeline completed with status='%s' in %.4fs.",
            summary["status"],
            summary["duration_seconds"],
        )
        return summary
