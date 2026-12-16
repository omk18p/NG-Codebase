# Project Decomposition

## 1. Main Stages of the Project

1. **Setup & Configuration:** Load settings from `.env`, validate dates and timeouts, and set up console + file logging.
2. **Extraction:** Validate currencies against `/currencies`, split the date range into calendar years, and fetch or load cached raw JSON from `data/raw/`.
3. **Transformation:** Flatten nested JSON into daily rows, quarantine invalid records with reasons, filter dates, remove duplicates, fill missing calendar dates, compute daily `%` changes, and classify movements.
4. **Loading:** Compute `inverse_rate`, deduplicate by `(date, base_currency, target_currency)`, and write `exchange_rates.csv`, `exchange_rates.json`, and `rejected_records.json` safely.
5. **Pipeline Orchestration:** Connect Extract, Transform, and Load through abstract interfaces, dependency injection, private run metrics, and context-manager support.
6. **Analysis & Reporting:** Run the six financial and data-quality analyses and generate `report.md`.
7. **Testing:** Verify all core rules and edge cases offline using plain `assert` tests.

---

## 2. Module Responsibilities

| File | Responsibility |
|---|---|
| `main.py` | Entry point; initializes logging, loads config, wires ETL components into `DataPipeline`, runs the pipeline, generates `report.md`, and prints run metrics. |
| `src/config.py` | Reads `.env` using `python-dotenv`, converts values (`list`, `bool`, `date`, `int`), sets `end_date = date.today()`, and validates settings. |
| `src/exceptions.py` | Defines three custom exceptions: `UnknownCurrencyError`, `APIExtractionError`, and `DataValidationError`. |
| `src/models.py` | Defines the `ExchangeRate` domain class with `@property` validation, `inverse`, `__eq__`, `from_api()`, `pct_change()`, and `__repr__()`. |
| `src/extractors.py` | Splits ranges with `year_windows()`, caches raw JSON in `data/raw/`, validates currency codes, and handles HTTP `429` / `5xx` / network retries (`2s`, `4s`, `8s`). |
| `src/transformers.py` | Flattens raw payloads, validates and quarantines bad records, filters date ranges, deduplicates, builds full calendars with forward-filling, computes `%` changes, and classifies rows. |
| `src/loaders.py` | Normalizes schema fields (`inverse_rate`), deduplicates rows, and writes processed CSV/JSON and rejected JSON atomically using temp files. |
| `src/pipeline.py` | Defines `BaseExtractor`, `BaseTransformer`, `BaseLoader`, concrete adapters, `ChainedTransformer`, and `DataPipeline` (with private `__metrics` and `with` support). |
| `src/report.py` | Runs the six business analyses (`statistics.stdev`, `USD` conversion, `USD -> JPY` cross-rate, gap-fill stats) and writes `report.md`. |
| `tests/test_pipeline.py` | Offline plain-`assert` test suite (18 tests) using mocked HTTP responses and temporary directories. |
| `explore.py` | Standalone warm-up script demonstrating basic `GET` and `POST` requests. |

---

## 3. How the Modules Connect

- `main.py` calls `load_config()` (`src/config.py`) and passes the `config` dictionary into `FrankfurterExtractor`, `ExchangeRateTransformer`, and `ExchangeRateLoader` (`src/pipeline.py`).
- Those three adapter classes delegate the actual work to `src/extractors.py`, `src/transformers.py`, and `src/loaders.py`.
- `DataPipeline` executes `extract() -> transform() -> load()` inside a `with` block, tracks execution counts and duration in private `__metrics`, and handles errors using `src/exceptions.py`.
- After `DataPipeline.run()` writes `data/processed/exchange_rates.json`, `main.py` passes that file path and `config` to `generate_report_from_file()` (`src/report.py`) to produce `report.md`.
