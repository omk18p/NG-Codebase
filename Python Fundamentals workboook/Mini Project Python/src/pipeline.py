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
from src.extractors import POLITE_DELAY_SECONDS, extract_historical_rates
from src.loaders import REJECTED_JSON_FILENAME, save_outputs, save_rejected_records
from src.transformers import transform_exchange_rates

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
        self.polite_delay = POLITE_DELAY_SECONDS if polite_delay is None else polite_delay

    def extract(self):
        """Extract raw yearly Frankfurter API JSON payloads using config."""
        return extract_historical_rates(
            self.config,
            request_func=self.request_func,
            polite_delay=self.polite_delay,
        )


class ExchangeRateTransformer(BaseTransformer):
    """Concrete transformer adapter wrapping transform_exchange_rates()."""

    def __init__(self, config):
        """Store configuration and initialize rejected records tracking."""
        self.config = config
        self.rejected_records = []

    def transform(self, data):
        """Transform raw yearly API payloads, capturing rejected records with reasons."""
        transformed_records, rejected_records = transform_exchange_rates(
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
        self.rejected_records = list(rejected_records) if rejected_records else []

    def save_rejected_only(self, rejected_records):
        """Persist rejected records without writing processed CSV/JSON outputs."""
        combined = self.rejected_records + (list(rejected_records) if rejected_records else [])
        rejected_path = os.path.join(
            self.config["rejected_data_dir"],
            REJECTED_JSON_FILENAME,
        )
        save_rejected_records(combined, rejected_path)
        return len(combined)

    def load(self, data, rejected_records=None):
        """Save processed CSV/JSON outputs and rejected JSON records."""
        combined = self.rejected_records + (list(rejected_records) if rejected_records else [])
        return save_outputs(
            data,
            self.config,
            rejected_records=combined,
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
    return list(getattr(transformer, "rejected_records", []))


def _count_extracted_records(extracted_data):
    """Count raw exchange-rate entries in extracted payloads."""
    if not isinstance(extracted_data, (list, tuple)):
        return 1 if extracted_data is not None else 0

    total = 0
    for item in extracted_data:
        if isinstance(item, dict) and isinstance(item.get("rates"), dict):
            for daily_rates in item["rates"].values():
                total += len(daily_rates) if isinstance(daily_rates, dict) else 1
        else:
            total += 1
    return total


def _count_transformed_records(transformed_data):
    """Count (valid, filled, unavailable) records in transformed output."""
    if not isinstance(transformed_data, (list, tuple)):
        return 0, 0, 0

    valid_count = 0
    filled_count = 0
    unavailable_count = 0

    for row in transformed_data:
        if isinstance(row, dict) and not row.get("is_available", row.get("rate") is not None):
            unavailable_count += 1
        else:
            valid_count += 1
            if isinstance(row, dict) and row.get("is_filled") is True:
                filled_count += 1

    return valid_count, filled_count, unavailable_count


def _create_initial_metrics(status="pending", start_time=None):
    """Build a fresh pipeline execution metrics dictionary."""
    return {
        "status": status,
        "start_time": start_time,
        "end_time": None,
        "duration_seconds": 0.0,
        "extracted_count": 0,
        "valid_count": 0,
        "rejected_count": 0,
        "filled_count": 0,
        "unavailable_count": 0,
        "loaded_count": 0,
    }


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
        self.__metrics = _create_initial_metrics()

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
        self.__metrics = _create_initial_metrics(
            status="running",
            start_time=datetime.now().isoformat(),
        )

        logger.info("Starting Currency Exchange Rate Tracker pipeline.")

        try:
            # 1. Extract
            raw_data = self.extractor.extract()
            extracted_count = _count_extracted_records(raw_data)
            self.__metrics["extracted_count"] = extracted_count
            logger.info("Extraction finished: %d raw rate entries.", extracted_count)

            # 2. Transform
            transformed_data = self.transformer.transform(raw_data)
            valid_count, filled_count, unavailable_count = _count_transformed_records(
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
                    self.__metrics["rejected_count"] = self.loader.save_rejected_only(
                        transformer_rejected
                    )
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

            if not isinstance(load_summary, dict) or "processed_count" not in load_summary:
                raise ValueError("Loader must return a summary dictionary with 'processed_count'.")

            loaded_count = load_summary["processed_count"]
            rejected_count = load_summary.get("rejected_count", len(transformer_rejected))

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
