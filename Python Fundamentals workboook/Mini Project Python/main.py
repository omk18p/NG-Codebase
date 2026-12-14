"""
Currency Exchange Rate Tracker — Main Entry Point.

Loads configuration, configures logging, wires the ETL components into
DataPipeline via dependency injection, executes the pipeline inside a
context manager, and prints a concise execution summary.
"""

import logging
import os
import sys

from src.config import load_config
from src.pipeline import (
    DataPipeline,
    ExchangeRateLoader,
    ExchangeRateTransformer,
    FrankfurterExtractor,
)
from src.report import generate_report_from_file


def configure_logging(log_file_path):
    """Configure root logging to write timestamps to both logs/pipeline.log and console."""
    log_dir = os.path.dirname(os.path.abspath(log_file_path))
    os.makedirs(log_dir, exist_ok=True)

    log_format = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    formatter = logging.Formatter(log_format)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    # Clear existing handlers if main() is invoked more than once
    root_logger.handlers.clear()

    file_handler = logging.FileHandler(log_file_path, encoding="utf-8")
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)

    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)


def main():
    """Run the Currency Exchange Rate Tracker ETL pipeline and return an exit code."""
    logging_ready = False
    logger = logging.getLogger(__name__)

    try:
        config = load_config()
        configure_logging(config["log_file"])
        logging_ready = True

        extractor = FrankfurterExtractor(config)
        transformer = ExchangeRateTransformer(config)
        loader = ExchangeRateLoader(config)

        with DataPipeline(extractor, transformer, loader) as pipeline:
            summary = pipeline.run()

        load_summary = summary.get("load_summary") or {}
        report_result = generate_report_from_file(
            load_summary["json_path"],
            config,
            output_path="report.md",
        )
    except Exception as error:
        if logging_ready:
            logger.error("Pipeline run aborted: %s", error)
        print(f"Pipeline execution failed: {error}")
        return 1

    print("\n=== Currency Exchange Rate Tracker — Pipeline Summary ===")
    print(f"Status            : {summary['status']}")
    print(f"Duration (sec)    : {summary['duration_seconds']:.4f}")
    print(f"Extracted count   : {summary['extracted_count']}")
    print(f"Valid count       : {summary['valid_count']}")
    print(f"Filled count      : {summary['filled_count']}")
    print(f"Unavailable count : {summary['unavailable_count']}")
    print(f"Rejected count    : {summary['rejected_count']}")
    print(f"Loaded count      : {summary['loaded_count']}")
    if load_summary.get("csv_path"):
        print(f"CSV Output        : {load_summary['csv_path']}")
    if load_summary.get("json_path"):
        print(f"JSON Output       : {load_summary['json_path']}")
    print(f"Report Output     : {report_result['report_path']}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
