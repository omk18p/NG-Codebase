# Decomposition Tree: Currency Exchange Rate Tracker (Milestone 1)

This decomposition breaks the **Currency Exchange Rate Tracker** project down into four clear hierarchy levels so a beginner Python developer can build, test, and document each piece step by step using **Core Python** (plus `requests` and `python-dotenv`, without NumPy or Pandas):

- **Level 1 (`1`):** Main Project — the complete end-to-end system.
- **Level 2 (`1.x`):** Major Modules / Stages — the nine core workstreams (Sections A–I).
- **Level 3 (`1.x.y`):** Individual Tasks — concrete deliverables or capabilities within each stage.
- **Level 4 (`1.x.y.z`):** Implementation Activities — small, actionable steps needed to complete each task.

---

## 1. Currency Exchange Rate Tracker *(Level 1: Main Project)*

An end-to-end Core Python data engineering pipeline that collects historical Indian Rupee (`INR`) exchange rates against `USD`, `EUR`, `GBP`, `JPY`, `AUD`, and `SGD` from `2021-01-01` to the current date using the Frankfurter API (`https://api.frankfurter.dev/v1`), cleans and gap-fills the data, classifies daily movements, stores outputs in CSV/JSON, and produces a financial analysis report.

---

### 1.1 Section A: Project Setup and Configuration *(Level 2: Major Module)*
> **What this accomplishes:** Establishes a clean, reproducible workspace with organized folders, isolated Python dependencies, externalized configuration, structured logging, and version control before any pipeline logic is written.

- **1.1.1 Design the project folder structure** *(Level 3: Task)*
  - 1.1.1.1 Define top-level directories for source code, raw/processed/rejected data, tests, logs, and documentation (`design/`, `src/`, `data/`, `tests/`, `logs/`). *(Level 4: Activity)*
  - 1.1.1.2 Organize source submodules cleanly by responsibility (configuration, extraction, transformation, domain models, loading, pipeline, analysis). *(Level 4: Activity)*
  - 1.1.1.3 Define a dedicated location for cached raw API responses and output reports. *(Level 4: Activity)*
- **1.1.2 Set up Python environment and dependencies** *(Level 3: Task)*
  - 1.1.2.1 Choose the target Python version and plan an isolated virtual environment. *(Level 4: Activity)*
  - 1.1.2.2 Identify required libraries strictly within project constraints: Core Python standard library (`datetime`, `json`, `csv`, `logging`, `os`, `time`, `statistics`, `abc`, `collections`) and allowed external packages (`requests`, `python-dotenv`), with tests using plain `assert` statements. *(Level 4: Activity)*
  - 1.1.2.3 Define dependency tracking via `requirements.txt` with pinned or compatible versions (without NumPy or Pandas). *(Level 4: Activity)*
- **1.1.3 Configure environment variables using `.env`** *(Level 3: Task)*
  - 1.1.3.1 List configurable runtime settings (API base URL, base currency `INR`, target currencies, start date `2021-01-01`, `USE_CACHE`, request timeout, retry limits, output paths). *(Level 4: Activity)*
  - 1.1.3.2 Plan a `.env.example` template with safe default placeholders for documentation and onboarding. *(Level 4: Activity)*
  - 1.1.3.3 Plan a local `.env` file containing actual runtime settings without hardcoding them in source files. *(Level 4: Activity)*
- **1.1.4 Build configuration management** *(Level 3: Task)*
  - 1.1.4.1 Design a central configuration loader using `python-dotenv` and `os` that reads `.env` values and applies sensible defaults. *(Level 4: Activity)*
  - 1.1.4.2 Define validation rules for configuration values (valid dates, positive timeouts, non-empty currency lists). *(Level 4: Activity)*
  - 1.1.4.3 Expose configuration as an immutable or structured settings object passed to pipeline components. *(Level 4: Activity)*
- **1.1.5 Design logging setup** *(Level 3: Task)*
  - 1.1.5.1 Choose log levels (`DEBUG`, `INFO`, `WARNING`, `ERROR`) and consistent log message formatting (timestamp, level, module, message) using Python's `logging` module. *(Level 4: Activity)*
  - 1.1.5.2 Plan dual output handlers for console monitoring and persistent log files. *(Level 4: Activity)*
  - 1.1.5.3 Ensure sensitive details are never logged and noisy third-party logs are controlled. *(Level 4: Activity)*
- **1.1.6 Initialize Git and `.gitignore`** *(Level 3: Task)*
  - 1.1.6.1 Plan repository initialization and branching/commit conventions. *(Level 4: Activity)*
  - 1.1.6.2 Specify `.gitignore` exclusions for `.env`, virtual environments, `__pycache__`, log files, IDE files, and temporary/cached data as appropriate. *(Level 4: Activity)*

---

### 1.2 Section B: API Exploration and Data Extraction *(Level 2: Major Module)*
> **What this accomplishes:** Studies the Frankfurter API contract, verifies currency availability, and reliably retrieves multi-year historical exchange rate data from `2021-01-01` to today while handling rate limits, errors, and local caching.

- **1.2.1 Understand the Frankfurter API** *(Level 3: Task)*
  - 1.2.1.1 Review available endpoints on `https://api.frankfurter.dev/v1` (supported currencies endpoint, latest rates, and date-range time-series endpoint). *(Level 4: Activity)*
  - 1.2.1.2 Identify supported query parameters (`base`, `symbols`) and date path formatting (`YYYY-MM-DD..YYYY-MM-DD`). *(Level 4: Activity)*
  - 1.2.1.3 Understand how the API represents weekends, ECB holidays, and missing trading days in responses. *(Level 4: Activity)*
- **1.2.2 Explore supported currencies** *(Level 3: Task)*
  - 1.2.2.1 Plan inspection and caching of the API's `/currencies` catalog using `requests` to obtain official currency codes and full names (loading from cache without an API request when `USE_CACHE=true` and a valid cached catalog exists). *(Level 4: Activity)*
  - 1.2.2.2 Check availability of `INR` as a base currency and each of the six target currencies (`USD`, `EUR`, `GBP`, `JPY`, `AUD`, `SGD`). *(Level 4: Activity)*
  - 1.2.2.3 Document any gaps or special API behaviors discovered for specific currencies before building the extractor. *(Level 4: Activity)*
- **1.2.3 Validate target currency codes** *(Level 3: Task)*
  - 1.2.3.1 Define format validation rules (3-letter uppercase alphabetic ISO 4217 format). *(Level 4: Activity)*
  - 1.2.3.2 Cross-check every requested target currency against the API's supported currency list before fetching historical data. *(Level 4: Activity)*
  - 1.2.3.3 Raise `UnknownCurrencyError` and halt execution immediately if any target currency is invalid or unsupported, before any time-series API calls are made. *(Level 4: Activity)*
- **1.2.4 Fetch historical exchange rates year by year (`2021` to today)** *(Level 3: Task)*
  - 1.2.4.1 Partition the overall range (`2021-01-01` through current date) into yearly date-range chunks (`2021`, `2022`, ..., current year) using `datetime`. *(Level 4: Activity)*
  - 1.2.4.2 Handle partial start/end year boundaries accurately (starting on `2021-01-01` and ending on today's date). *(Level 4: Activity)*
  - 1.2.4.3 Assemble the yearly responses into a unified extraction output for downstream transformation. *(Level 4: Activity)*
- **1.2.5 Configure API parameters and timeouts** *(Level 3: Task)*
  - 1.2.5.1 Standardize request URL construction, headers, and query parameters (`base=INR`, `symbols=...`). *(Level 4: Activity)*
  - 1.2.5.2 Enforce explicit connect/read request timeouts on every `requests` HTTP call to prevent hanging runs. *(Level 4: Activity)*
- **1.2.6 Implement retry logic and HTTP `429` handling** *(Level 3: Task)*
  - 1.2.6.1 Identify retryable status codes (HTTP `429` Too Many Requests and transient `5xx` server errors) and `requests.exceptions.RequestException` network/timeout errors (no bare `except:`). *(Level 4: Activity)*
  - 1.2.6.2 Design exponential backoff with explicit retry delays of `2`, `4`, and `8` seconds (max 3 retries) using `time.sleep()`. *(Level 4: Activity)*
  - 1.2.6.3 Respect `Retry-After` response headers when HTTP `429` is returned, plus a polite delay between calls. *(Level 4: Activity)*
- **1.2.7 Cache raw API responses** *(Level 3: Task)*
  - 1.2.7.1 Define raw cache naming conventions in `data/raw/` for both the `/currencies` catalog response and each yearly historical response. *(Level 4: Activity)*
  - 1.2.7.2 Implement `USE_CACHE` logic: when `USE_CACHE=true` and valid cached files exist (for `/currencies` and yearly data), load raw JSON directly without API requests; when missing or `USE_CACHE=false`, fetch from the API and save to cache. *(Level 4: Activity)*
  - 1.2.7.3 Include metadata or timestamps so cached payloads remain auditable and reproducible. *(Level 4: Activity)*
- **1.2.8 Handle API errors gracefully** *(Level 3: Task)*
  - 1.2.8.1 Handle network failures, DNS/connection errors, and request timeouts cleanly using `try / except / else / finally` where appropriate. *(Level 4: Activity)*
  - 1.2.8.2 Handle non-retryable HTTP client errors (`4xx`), malformed JSON responses, and unexpected payload schemas. *(Level 4: Activity)*
  - 1.2.8.3 Define at least two custom exceptions in `src/exceptions.py` — specifically `UnknownCurrencyError` (invalid or unsupported currency code) and `APIError` (4xx/unrecoverable API errors) — and raise them with logged context when extraction fails. *(Level 4: Activity)*

---

### 1.3 Section C: Data Validation and Transformation *(Level 2: Major Module)*
> **What this accomplishes:** Converts nested raw API JSON into clean, flat, validated Core Python records, quarantines bad records with clear reasons, reshapes data using dictionaries, and fills non-trading calendar gaps accurately.

- **1.3.1 Understand nested JSON response structure** *(Level 3: Task)*
  - 1.3.1.1 Map top-level API response keys (`base`, `start_date`, `end_date`, `rates`). *(Level 4: Activity)*
  - 1.3.1.2 Map the two-level nested `rates` dictionary structure (`date -> currency_code -> rate_value`). *(Level 4: Activity)*
- **1.3.2 Flatten JSON into `date`, `currency`, and `rate` records** *(Level 3: Task)*
  - 1.3.2.1 Iterate over each date key and nested currency-rate pair using Core Python loops to emit a list of flat record dictionaries. *(Level 4: Activity)*
  - 1.3.2.2 Normalize data types during flattening (`datetime.date` or ISO date string, uppercase currency string, `float` rate). *(Level 4: Activity)*
- **1.3.3 Validate required fields** *(Level 3: Task)*
  - 1.3.3.1 Check presence and non-null status of `date`, `currency`, and `rate` in every record. *(Level 4: Activity)*
  - 1.3.3.2 Validate date format/bounds (`>= 2021-01-01` and `<= today`), valid currency code, and finite positive numeric rate (`rate > 0`). *(Level 4: Activity)*
- **1.3.4 Separate invalid records into rejected data with reasons** *(Level 3: Task)*
  - 1.3.4.1 Route failing records away from the valid list instead of crashing the whole pipeline. *(Level 4: Activity)*
  - 1.3.4.2 Attach a descriptive rejection reason (and original raw record payload) to every rejected dictionary entry. *(Level 4: Activity)*
  - 1.3.4.3 Track valid vs. rejected record counts for pipeline observability. *(Level 4: Activity)*
- **1.3.5 Structure records using Core Python collections and reshape to wide format** *(Level 3: Task)*
  - 1.3.5.1 Store validated flat records as a list of dictionaries with typed values (`datetime.date`, `str`, `float`). *(Level 4: Activity)*
  - 1.3.5.2 Sort records chronologically using `sorted()` with a `lambda` key and handle any duplicate `(date, currency)` entries deterministically. *(Level 4: Activity)*
  - 1.3.5.3 Reshape records into a wide-format nested dictionary (`{date: {currency: rate}}`) using loops to align exchange rates across dates. *(Level 4: Activity)*
- **1.3.6 Generate a complete calendar date range and forward-fill missing rates** *(Level 3: Task)*
  - 1.3.6.1 Build a continuous daily calendar date list from `2021-01-01` through the end date using `datetime` (`timedelta(days=1)`). *(Level 4: Activity)*
  - 1.3.6.2 Walk every calendar date in order per currency, checking whether an observed API rate exists in the wide lookup dictionary. *(Level 4: Activity)*
  - 1.3.6.3 Apply forward-fill so weekends and ECB holidays carry forward the most recent prior published rate. *(Level 4: Activity)*
  - 1.3.6.4 Handle leading missing dates (such as `2021-01-01` if it is a holiday with no prior rate) without inventing a rate: keep `rate = None`, `is_filled = True`, `pct_change = None`, and mark the row as unavailable (`classification = "Unavailable"`), ensuring such rows are excluded from percentage-change calculations and financial analysis. *(Level 4: Activity)*
- **1.3.7 Maintain an `is_filled` column and consistent processed schema** *(Level 3: Task)*
  - 1.3.7.1 Identify which dates were missing prior to forward-filling versus originally observed from the API. *(Level 4: Activity)*
  - 1.3.7.2 Record a boolean `is_filled` field (`True` for gap-filled rows, `False` for observed API trading days) in every processed record dictionary. *(Level 4: Activity)*
  - 1.3.7.3 Convert the gap-filled structure back into a sorted list of record dictionaries using `target_currency` in the final processed dataset schema (while local loop variables may remain `currency`), preserving `is_filled` and calculated metrics. *(Level 4: Activity)*

---

### 1.4 Section D: Business Logic and OOP *(Level 2: Major Module)*
> **What this accomplishes:** Models exchange rate domain rules cleanly using Object-Oriented Programming, encapsulating validation, inverse conversions, daily percentage change math, and movement classification rules.

- **1.4.1 Design the `ExchangeRate` domain class** *(Level 3: Task)*
  - 1.4.1.1 Define core attributes (`date`, `base_currency`, `target_currency`, `rate`, and optional `is_filled` flag). *(Level 4: Activity)*
  - 1.4.1.2 Implement rate validation using `@property` (getter and setter enforcing positive, finite numeric rates). *(Level 4: Activity)*
  - 1.4.1.3 Implement an `inverse` `@property` that returns the reciprocal rate (`1 / rate`, e.g., currency-to-INR when base is INR). *(Level 4: Activity)*
  - 1.4.1.4 Implement `__eq__` (value-based equality on date, currencies, and rate) and `__repr__` (clear developer-friendly representation). *(Level 4: Activity)*
  - 1.4.1.5 Implement a `from_api()` `@classmethod` factory to construct validated `ExchangeRate` objects from raw API record data. *(Level 4: Activity)*
  - 1.4.1.6 Implement a `pct_change()` `@staticmethod` to compute percentage change between previous and current rates with zero/missing-value safety. *(Level 4: Activity)*
- **1.4.2 Calculate daily percentage changes** *(Level 3: Task)*
  - 1.4.2.1 Compute day-over-day percentage change per currency along the sorted timeline using `pct_change()`. *(Level 4: Activity)*
  - 1.4.2.2 Handle the first available day for each currency (where no prior day exists) as `None` rather than `0%`. *(Level 4: Activity)*
- **1.4.3 Classify daily currency movements** *(Level 3: Task)*
  - 1.4.3.1 Define clear threshold boundaries for `Big move` (`>= 1.0%`), `Notable` (`>= 0.5%` and `< 1.0%`), `Stable` (`< 0.5%`), and `No history` (first real trading day) based on absolute daily percentage change. *(Level 4: Activity)*
  - 1.4.3.2 Assign `No history` when no valid prior observation exists for comparison. *(Level 4: Activity)*
  - 1.4.3.3 Ensure gap-filled rows (`is_filled == True`) are labeled `Filled` (with `pct_change = None`), leading missing rows with no prior rate (`rate == None`) are kept unavailable (`classification = "Unavailable"`, `pct_change = None`), and both are excluded from real market movement classifications, `previous_real_rate` updates, and financial analysis. *(Level 4: Activity)*

---

### 1.5 Section E: Pipeline Architecture *(Level 2: Major Module)*
> **What this accomplishes:** Establishes a modular, extensible ETL architecture using abstract base classes (`abc`), composition, dependency injection, resource safety, and internal execution metrics.

- **1.5.1 Define abstract ETL interfaces** *(Level 3: Task)*
  - 1.5.1.1 Create abstract `BaseExtractor` using `abc.ABC` and `@abstractmethod` with a standard extraction method contract. *(Level 4: Activity)*
  - 1.5.1.2 Create abstract `BaseTransformer` using `abc.ABC` with a standard transformation method contract. *(Level 4: Activity)*
  - 1.5.1.3 Create abstract `BaseLoader` using `abc.ABC` with a standard loading method contract. *(Level 4: Activity)*
- **1.5.2 Implement concrete ETL components** *(Level 3: Task)*
  - 1.5.2.1 Design concrete extractor(s) implementing `BaseExtractor` for the Frankfurter API (with caching and retry support). *(Level 4: Activity)*
  - 1.5.2.2 Design concrete transformers implementing `BaseTransformer` (flattening/validation, gap-filling, percentage change & classification). *(Level 4: Activity)*
  - 1.5.2.3 Design concrete loaders implementing `BaseLoader` for CSV, JSON, and rejected-records output. *(Level 4: Activity)*
- **1.5.3 Implement `ChainedTransformer`** *(Level 3: Task)*
  - 1.5.3.1 Accept an ordered sequence of `BaseTransformer` instances. *(Level 4: Activity)*
  - 1.5.3.2 Pass the output of each transformer seamlessly as the input to the next transformer. *(Level 4: Activity)*
- **1.5.4 Implement `DataPipeline` orchestration** *(Level 3: Task)*
  - 1.5.4.1 Use dependency injection to accept `extractor`, `transformer`, and `loader`(s) in the pipeline constructor. *(Level 4: Activity)*
  - 1.5.4.2 Maintain private pipeline metrics (e.g., run duration, extracted count, valid count, rejected count, filled count, loaded count) with read-only accessors. *(Level 4: Activity)*
  - 1.5.4.3 Implement context manager support (`__enter__` and `__exit__`) to initialize and cleanly release resources (HTTP sessions, file handles, run summaries). *(Level 4: Activity)*
  - 1.5.4.4 Connect extraction, transformation, and loading in a cohesive `run()` workflow with error handling and logging. *(Level 4: Activity)*

---

### 1.6 Section F: Data Loading and Storage *(Level 2: Major Module)*
> **What this accomplishes:** Persists raw, processed, and rejected datasets safely and idempotently using Core Python `csv` and `json` modules so rerunning the pipeline produces clean, duplicate-free outputs.

- **1.6.1 Save processed records into CSV** *(Level 3: Task)*
  - 1.6.1.1 Define the CSV column schema (`date`, `base_currency`, `target_currency`, `rate`, `inverse_rate`, `is_filled`, `pct_change`, `classification`). *(Level 4: Activity)*
  - 1.6.1.2 Write rows using `csv.DictWriter` with standardized `YYYY-MM-DD` date strings, consistent numeric formatting, `newline=""`, and UTF-8 encoding. *(Level 4: Activity)*
- **1.6.2 Save processed records into JSON** *(Level 3: Task)*
  - 1.6.2.1 Define the JSON output structure (records array and/or run metadata envelope) written via `json.dump()` with readable indentation. *(Level 4: Activity)*
  - 1.6.2.2 Ensure non-JSON types (`datetime.date`, `None`) are serialized cleanly without errors. *(Level 4: Activity)*
- **1.6.3 Enforce proper file handling and directory safety** *(Level 3: Task)*
  - 1.6.3.1 Ensure target output directories are created automatically using `os.makedirs(..., exist_ok=True)` if missing. *(Level 4: Activity)*
  - 1.6.3.2 Use `with open(...)` context managers and safe write patterns to avoid partially written files on failure. *(Level 4: Activity)*
- **1.6.4 Prevent duplicate records during reruns** *(Level 3: Task)*
  - 1.6.4.1 Define unique record keys (e.g., `(date, base_currency, target_currency)`) using a `set` or dictionary keyed by tuple. *(Level 4: Activity)*
  - 1.6.4.2 Choose an idempotent write strategy (deduplicate before saving or overwrite/upsert cleanly by key on rerun). *(Level 4: Activity)*
- **1.6.5 Maintain raw, processed, and rejected data separately** *(Level 3: Task)*
  - 1.6.5.1 Store unmodified API JSON payloads in the `raw` storage area. *(Level 4: Activity)*
  - 1.6.5.2 Store cleaned, gap-filled, enriched CSV and JSON files in the `processed` storage area. *(Level 4: Activity)*
  - 1.6.5.3 Store invalid records with rejection reasons in a dedicated `rejected` storage area. *(Level 4: Activity)*

---

### 1.7 Section G: Data Analysis and Reporting *(Level 2: Major Module)*
> **What this accomplishes:** Queries the processed dataset using Core Python loops, dictionaries, `sorted()`, and `statistics.stdev()` to answer all six required financial and data-quality questions and compiles findings into `report.md`.

- **1.7.1 Question 1 — INR appreciation/depreciation since `2021-01-01` and ranking** *(Level 3: Task)*
  - 1.7.1.1 Exclude unavailable leading rows (`rate == None`) and extract the baseline rate (first available real trading rate on or after `2021-01-01`) and the latest available rate for each of the six currencies. *(Level 4: Activity)*
  - 1.7.1.2 Calculate total percentage change using Core Python arithmetic and determine whether INR weakened or strengthened against each currency. *(Level 4: Activity)*
  - 1.7.1.3 Rank all six currencies using `sorted()` with a `lambda` key from largest INR weakening to largest strengthening (clearly labeled). *(Level 4: Activity)*
- **1.7.2 Question 2 — Most volatile currency** *(Level 3: Task)*
  - 1.7.2.1 Filter to genuine market-day observations (`is_filled == False` and `rate is not None`) with non-null `pct_change` values. *(Level 4: Activity)*
  - 1.7.2.2 Check that at least two valid daily percentage changes exist (`len >= 2`) before calling `statistics.stdev()` for each currency; otherwise, report insufficient data. *(Level 4: Activity)*
  - 1.7.2.3 Compare values across all currencies with sufficient data and identify the most volatile currency. *(Level 4: Activity)*
- **1.7.3 Question 3 — `Big move` days per currency, per year** *(Level 3: Task)*
  - 1.7.3.1 Filter processed records to rows classified as `Big move` (excluding filled and unavailable rows). *(Level 4: Activity)*
  - 1.7.3.2 Group counts by `(target_currency, year)` using nested dictionaries or `collections.defaultdict` (`2021` through current year) into a summary matrix. *(Level 4: Activity)*
- **1.7.4 Question 4 — Best vs. worst day each month (last 12 months) for converting ₹1,00,000 to USD** *(Level 3: Task)*
  - 1.7.4.1 Isolate the trailing 12-month window of available `USD` exchange rate records (`rate is not None`) using `datetime`. *(Level 4: Activity)*
  - 1.7.4.2 Compute USD received for `₹1,00,000` on each day (`100000 * INR_to_USD_rate`). *(Level 4: Activity)*
  - 1.7.4.3 Group records by `YYYY-MM` dictionary key to find the best day (maximum USD), worst day (minimum USD), and the exact dollar difference between them. *(Level 4: Activity)*
- **1.7.5 Question 5 — USD to JPY cross rate comparison against direct API call** *(Level 3: Task)*
  - 1.7.5.1 Compute implied `USD -> JPY` cross rates from the INR-based dataset (`INR->JPY / INR->USD`) for the exact comparison date `D` (where both rates are available). *(Level 4: Activity)*
  - 1.7.5.2 Fetch the direct `USD -> JPY` rate from the Frankfurter API via `requests` for the exact same date `D` (matching the `/latest?from=USD&to=JPY` date or querying `/<D>?from=USD&to=JPY`). *(Level 4: Activity)*
  - 1.7.5.3 Calculate absolute and percentage differences between the derived cross rate and direct API rate on that same date and explain any rounding/triangulation variance. *(Level 4: Activity)*
- **1.7.6 Question 6 — Gap-filled calendar days and percentage of total rows** *(Level 3: Task)*
  - 1.7.6.1 Count total rows where `is_filled == True` versus total rows in the processed dataset using loops or sums. *(Level 4: Activity)*
  - 1.7.6.2 Calculate the exact percentage of gap-filled rows and relate the count to weekends and ECB holidays. *(Level 4: Activity)*
- **1.7.7 Compile the financial report (`report.md`)** *(Level 3: Task)*
  - 1.7.7.1 Structure findings with clear headings, summary tables, exact dates, and supporting metrics for all six questions. *(Level 4: Activity)*
  - 1.7.7.2 Add brief analytical interpretation explaining trends and caveats (such as gap-filling assumptions). *(Level 4: Activity)*

---

### 1.8 Section H: Testing and Quality Assurance *(Level 2: Major Module)*
> **What this accomplishes:** Verifies correctness, edge-case handling, and end-to-end reliability across every component in `tests/test_pipeline.py` (run with `python tests/test_pipeline.py`) using plain `assert` statements and deterministic test fixtures, as required by the assignment.

- **1.8.1 Test JSON flattening** *(Level 3: Task)*
  - 1.8.1.1 Verify `flatten()` turns a hand-written nested dictionary into the expected flat keys and records using plain `assert` checks. *(Level 4: Activity)*
  - 1.8.1.2 Verify empty `rates` payloads and single-day responses are handled cleanly. *(Level 4: Activity)*
- **1.8.2 Test invalid records and rejection handling** *(Level 3: Task)*
  - 1.8.2.1 Test missing required fields, null values, negative/zero rates, non-numeric rates, and invalid date formats using plain `assert` checks. *(Level 4: Activity)*
  - 1.8.2.2 Confirm invalid records are routed to `data/rejected/` with accurate `reason` fields while valid records proceed. *(Level 4: Activity)*
- **1.8.3 Test currency code validation** *(Level 3: Task)*
  - 1.8.3.1 Test valid 3-letter ISO currency codes (including all six target currencies). *(Level 4: Activity)*
  - 1.8.3.2 Verify with plain `assert` that a bad code in `TARGETS` stops the run with `UnknownCurrencyError` before any historical time-series API call. *(Level 4: Activity)*
- **1.8.4 Test `ExchangeRate` domain model validation and methods** *(Level 3: Task)*
  - 1.8.4.1 Verify with plain `assert` that `@property` rate validation accepts positive rates and `ExchangeRate(rate=0)` (or negative/invalid rates) raises `ValueError`. *(Level 4: Activity)*
  - 1.8.4.2 Test `inverse` property accuracy, `__eq__` comparisons, and `__repr__` formatting. *(Level 4: Activity)*
  - 1.8.4.3 Test `from_api()` classmethod construction and `pct_change()` staticmethod calculations and edge cases. *(Level 4: Activity)*
- **1.8.5 Test percentage change classifications and dry-run table** *(Level 3: Task)*
  - 1.8.5.1 Verify with plain `assert` that the business rule produces the exact expected label for every row of the Milestone 1 dry-run table (including `Big move`, `Notable`, `Stable`, `No history`, and exact boundary values). *(Level 4: Activity)*
  - 1.8.5.2 Verify no `is_filled` row is ever labeled `Big move`, `Notable`, or `Stable`, and leading unavailable rows (`rate == None`) are labeled `Unavailable` and excluded from movement analysis. *(Level 4: Activity)*
- **1.8.6 Test gap filling and calendar completeness** *(Level 3: Task)*
  - 1.8.6.1 Verify with plain `assert` that after gap-filling, every currency has one row for every calendar date in the range (across weekends and multi-day holidays). *(Level 4: Activity)*
  - 1.8.6.2 Verify forward-fill values match the last valid prior trading day, leading unavailable dates keep `rate == None`, and `is_filled` flags are set accurately. *(Level 4: Activity)*
- **1.8.7 Test pipeline execution and data loading** *(Level 3: Task)*
  - 1.8.7.1 Test `ChainedTransformer` and `DataPipeline` with mocked/cached inputs, context manager lifecycle, private `__metrics`, and verify with plain `assert` that after a full run `status == "success"` and `rows_loaded > 0`. *(Level 4: Activity)*
  - 1.8.7.2 Verify successful CSV and JSON file creation (`target_currency` schema), accuracy, and duplicate prevention across repeated runs. *(Level 4: Activity)*
- **1.8.8 Verify all project-specific checks** *(Level 3: Task)*
  - 1.8.8.1 Test HTTP `429` (`Retry-After`), retry backoff (`2 s`, `4 s`, `8 s`), currency catalog/yearly cache hits, and `APIError` handling with mocked responses. *(Level 4: Activity)*
  - 1.8.8.2 Run `python tests/test_pipeline.py` and confirm every plain `assert` check (Section 6 and Section 13) passes without failures. *(Level 4: Activity)*

---

### 1.9 Section I: Documentation and Deliverables *(Level 2: Major Module)*
> **What this accomplishes:** Packages all technical documentation, analytical outputs, codebase artifacts, and presentation materials so the project is easy to run, review, demonstrate, and defend.

- **1.9.1 Author `README.md`** *(Level 3: Task)*
  - 1.9.1.1 Document project overview, target currencies, folder structure, and prerequisites. *(Level 4: Activity)*
  - 1.9.1.2 Write step-by-step setup instructions (`.env`, virtual environment, `requests` and `python-dotenv` installation) and commands to run the pipeline, analysis, and tests. *(Level 4: Activity)*
- **1.9.2 Finalize `report.md` and technical documentation** *(Level 3: Task)*
  - 1.9.2.1 Review `report.md` for accuracy against processed data and clarity across all six business questions. *(Level 4: Activity)*
  - 1.9.2.2 Compile API exploration notes (endpoint behavior, supported currency findings, rate-limit observations). *(Level 4: Activity)*
  - 1.9.2.3 Write design documentation (`design/decomposition.md`, `design/pseudocode.md`, `design/flowchart.md` covering architecture, OOP choices, Core Python data structures, gap-filling, and classification rules). *(Level 4: Activity)*
  - 1.9.2.4 Write test documentation (test strategy, coverage summary, how to execute tests). *(Level 4: Activity)*
- **1.9.3 Prepare final project package** *(Level 3: Task)*
  - 1.9.3.1 Clean up temporary scratch files and verify the final project folder matches the documented structure. *(Level 4: Activity)*
  - 1.9.3.2 Verify clean Git commit history and publish to the GitHub repository or create a clean ZIP archive. *(Level 4: Activity)*
- **1.9.4 Prepare presentation and assessment deliverables** *(Level 3: Task)*
  - 1.9.4.1 Outline and rehearse a focused **5-minute project demonstration** (problem, pipeline run, outputs, key report insights). *(Level 4: Activity)*
  - 1.9.4.2 Prepare for a **15-minute viva** by reviewing design trade-offs (year-by-year extraction, caching, Core Python reshaping and forward-fill + `is_filled`, OOP properties, abstract base classes, dependency injection, `statistics.stdev()`, and cross-rate math). *(Level 4: Activity)*
