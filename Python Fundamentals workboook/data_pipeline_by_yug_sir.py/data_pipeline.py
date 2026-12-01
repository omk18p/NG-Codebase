"""A small, reusable Extract-Transform-Load (ETL) pipeline.

This file completes the four lab exercises.  Run it directly to create a
sample input CSV, process it, and print the final pipeline metrics.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import csv
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import time
from typing import Any


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

Record = dict[str, Any]


# ---------------------------------------------------------------------------
# Extractors
# ---------------------------------------------------------------------------
class BaseExtractor(ABC):
    """Abstract base class for anything that produces records."""

    def __init__(self, source_name: str) -> None:
        self.source_name = source_name
        self.rows_extracted = 0
        self._extract_time = 0.0

    @abstractmethod
    def extract(self) -> list[Record]:
        """Return records from the source."""

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}({self.source_name!r})"


class CSVExtractor(BaseExtractor):
    def __init__(self, source_name: str, file_path: str | Path) -> None:
        super().__init__(source_name)
        self.file_path = Path(file_path)

    def extract(self) -> list[Record]:
        start = time.perf_counter()
        logger.info("Extracting from CSV: %s", self.file_path)
        with self.file_path.open(newline="", encoding="utf-8") as file:
            records = list(csv.DictReader(file))

        self.rows_extracted = len(records)
        self._extract_time = time.perf_counter() - start
        logger.info("Extracted %d rows in %.2fs", self.rows_extracted, self._extract_time)
        return records


class JSONExtractor(BaseExtractor):
    def __init__(self, source_name: str, file_path: str | Path) -> None:
        super().__init__(source_name)
        self.file_path = Path(file_path)

    def extract(self) -> list[Record]:
        start = time.perf_counter()
        logger.info("Extracting from JSON: %s", self.file_path)
        with self.file_path.open(encoding="utf-8") as file:
            data = json.load(file)

        records = data if isinstance(data, list) else [data]
        self.rows_extracted = len(records)
        self._extract_time = time.perf_counter() - start
        logger.info("Extracted %d rows in %.2fs", self.rows_extracted, self._extract_time)
        return records


# ---------------------------------------------------------------------------
# Transformers
# ---------------------------------------------------------------------------
class BaseTransformer(ABC):
    @abstractmethod
    def transform(self, data: list[Record]) -> list[Record]:
        """Return transformed records."""


class CleanTransformer(BaseTransformer):
    """Remove records missing required values and, optionally, duplicates."""

    def __init__(self, null_cols: list[str] | None = None, drop_duplicates: bool = True) -> None:
        self.null_cols = null_cols or []
        self.drop_duplicates = drop_duplicates

    def transform(self, data: list[Record]) -> list[Record]:
        logger.info("Cleaning %d rows...", len(data))
        if self.null_cols:
            data = [record for record in data if all(record.get(column) for column in self.null_cols)]

        if self.drop_duplicates:
            seen: set[tuple[tuple[str, str], ...]] = set()
            unique: list[Record] = []
            for record in data:
                # JSON text makes nested lists/dicts and other values comparable.
                key = tuple(sorted((key, json.dumps(value, sort_keys=True, default=str)) for key, value in record.items()))
                if key not in seen:
                    seen.add(key)
                    unique.append(record)
            data = unique

        logger.info("%d rows after cleaning.", len(data))
        return data


class UpperCaseTransformer(BaseTransformer):
    """Convert every string value in each record to uppercase."""

    def transform(self, data: list[Record]) -> list[Record]:
        logger.info("Converting string values to uppercase...")
        return [
            {key: value.upper() if isinstance(value, str) else value for key, value in record.items()}
            for record in data
        ]


class ChainedTransformer(BaseTransformer):
    """Apply transformers in their supplied order."""

    def __init__(self, transformers: list[BaseTransformer]) -> None:
        self.transformers = transformers

    def transform(self, data: list[Record]) -> list[Record]:
        for transformer in self.transformers:
            data = transformer.transform(data)
        return data


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------
class BaseLoader(ABC):
    def __init__(self, destination: str | Path) -> None:
        self.destination = Path(destination)
        self.rows_loaded = 0

    @abstractmethod
    def load(self, data: list[Record]) -> int:
        """Write records and return how many were written."""


class CSVLoader(BaseLoader):
    def load(self, data: list[Record]) -> int:
        logger.info("Writing %d rows to %s", len(data), self.destination)
        if not data:
            self.rows_loaded = 0
            return 0

        with self.destination.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=data[0].keys())
            writer.writeheader()
            writer.writerows(data)
        self.rows_loaded = len(data)
        return self.rows_loaded


class JSONLoader(BaseLoader):
    def load(self, data: list[Record]) -> int:
        logger.info("Writing %d rows to %s", len(data), self.destination)
        with self.destination.open("w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
        self.rows_loaded = len(data)
        return self.rows_loaded


# ---------------------------------------------------------------------------
# Pipeline orchestration
# ---------------------------------------------------------------------------
class DataPipeline:
    """Orchestrate Extract -> Transform -> Load with retries per phase."""

    def __init__(
        self,
        name: str,
        extractor: BaseExtractor,
        transformer: BaseTransformer,
        loader: BaseLoader,
        max_retries: int = 3,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries must be zero or greater")
        self.name = name
        self.extractor = extractor
        self.transformer = transformer
        self.loader = loader
        self.max_retries = max_retries
        self.__metrics: dict[str, Any] = self._new_metrics()

    @staticmethod
    def _new_metrics() -> dict[str, Any]:
        return {
            "status": "idle",
            "rows_extracted": 0,
            "rows_transformed": 0,
            "rows_loaded": 0,
            "duration_sec": 0.0,
            "started_at": None,
            "finished_at": None,
            "errors": [],
        }

    def run(self) -> dict[str, Any]:
        """Execute the ETL pipeline and return a safe metrics snapshot."""
        self.__metrics = self._new_metrics()
        self.__metrics["started_at"] = datetime.now(timezone.utc).isoformat()
        self.__metrics["status"] = "running"
        start = time.perf_counter()
        logger.info("Pipeline [%s] STARTED", self.name)
        try:
            raw_data = self._extract()
            clean_data = self._transform(raw_data)
            self._load(clean_data)
            self.__metrics["status"] = "success"
            logger.info("Pipeline [%s] COMPLETED successfully.", self.name)
        except Exception:
            self.__metrics["status"] = "failed"
            logger.exception("Pipeline [%s] FAILED", self.name)
            raise
        finally:
            self.__metrics["duration_sec"] = round(time.perf_counter() - start, 3)
            self.__metrics["finished_at"] = datetime.now(timezone.utc).isoformat()
        return self.get_metrics()

    @property
    def status(self) -> str:
        return self.__metrics["status"]

    def get_metrics(self) -> dict[str, Any]:
        """Return metrics without exposing the pipeline's mutable internals."""
        metrics = dict(self.__metrics)
        metrics["errors"] = list(self.__metrics["errors"])
        return metrics

    def _with_retries(self, phase: str, operation):
        """Run one operation, retrying failures after 1, 2, 4 ... seconds."""
        for attempt in range(self.max_retries + 1):
            try:
                return operation()
            except Exception as error:
                attempt_number = attempt + 1
                self.__metrics["errors"].append(
                    f"{phase}, attempt {attempt_number}: {type(error).__name__}: {error}"
                )
                if attempt == self.max_retries:
                    raise
                delay = 2 ** attempt
                logger.warning(
                    "%s failed (attempt %d/%d): %s. Retrying in %ds.",
                    phase, attempt_number, self.max_retries + 1, error, delay,
                )
                time.sleep(delay)

    def _extract(self) -> list[Record]:
        logger.info(" [E] Extract phase...")
        data = self._with_retries("extract", self.extractor.extract)
        self.__metrics["rows_extracted"] = len(data)
        return data

    def _transform(self, data: list[Record]) -> list[Record]:
        logger.info(" [T] Transform phase...")
        result = self._with_retries("transform", lambda: self.transformer.transform(data))
        self.__metrics["rows_transformed"] = len(result)
        return result

    def _load(self, data: list[Record]) -> None:
        logger.info(" [L] Load phase...")
        self.__metrics["rows_loaded"] = self._with_retries("load", lambda: self.loader.load(data))

    def __enter__(self) -> "DataPipeline":
        logger.info("Entering pipeline context: %s", self.name)
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        logger.info(
            "Pipeline [%s] context exited; status=%s, duration=%ss",
            self.name, self.status, self.__metrics["duration_sec"],
        )
        # False means exceptions are not silently suppressed.
        return False

    def __repr__(self) -> str:
        return (
            f"DataPipeline({self.name!r}, extractor={self.extractor!r}, "
            f"loader={str(self.loader.destination)!r})"
        )


def write_sample_csv(path: Path) -> None:
    """Exercise 1 data: one missing email and one duplicate record."""
    rows = [
        {"name": "Ada Lovelace", "email": "ada@example.com", "age": "36", "city": "London"},
        {"name": "Grace Hopper", "email": "", "age": "85", "city": "New York"},
        {"name": "Alan Turing", "email": "alan@example.com", "age": "41", "city": "Manchester"},
        {"name": "Ada Lovelace", "email": "ada@example.com", "age": "36", "city": "London"},
    ]
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["name", "email", "age", "city"])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    input_path = Path("customers_raw.csv")
    output_path = Path("customers_clean.csv")
    write_sample_csv(input_path)

    # Exercise 1 uses CSVExtractor + CSVLoader.  Exercise 2 chains cleaning
    # before uppercase conversion.  Exercises 3 and 4 are in DataPipeline.
    with DataPipeline(
        name="customer_etl",
        extractor=CSVExtractor("crm", input_path),
        transformer=ChainedTransformer([
            CleanTransformer(null_cols=["email", "name"], drop_duplicates=True),
            UpperCaseTransformer(),
        ]),
        loader=CSVLoader(output_path),
        max_retries=3,
    ) as pipeline:
        metrics = pipeline.run()

    print("\n--- Pipeline Metrics ---")
    for key, value in metrics.items():
        print(f" {key:<20}: {value}")
