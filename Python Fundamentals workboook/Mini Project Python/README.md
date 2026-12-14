# Currency Exchange Rate Tracker

An end-to-end Python data engineering pipeline that collects historical Indian Rupee (`INR`) exchange rates against six major currencies (`USD`, `EUR`, `GBP`, `JPY`, `AUD`, and `SGD`) from the Frankfurter API, cleans and gap-fills calendar dates, classifies daily currency movements, exports structured CSV and JSON datasets, and generates a financial analysis report (`report.md`).

Built entirely with **Core Python**, `requests`, and `python-dotenv`—without NumPy or Pandas—so every stage of the pipeline is transparent, modular, and easy to understand.

---

## Key Features

- **Historical Exchange-Rate Extraction:** Fetches `INR` reference rates from `2021-01-01` through the current date.
- **Pre-Flight Currency Validation:** Validates `BASE_CURRENCY` and all `TARGETS` against the Frankfurter `/currencies` catalog before running historical requests, raising `UnknownCurrencyError` if any code is unsupported.
- **Year-Wise API Fetching:** Splits multi-year date ranges into calendar-year windows (`year_windows`) for reliable extraction.
- **Offline JSON Caching:** Caches `/currencies`, yearly time-series payloads, and USD-to-JPY cross-rate responses in `data/raw/` when `USE_CACHE=true`.
- **Retry & Rate-Limit Handling:** Catches `requests.exceptions.RequestException`, retries transient network and `5xx` errors with `2s`, `4s`, and `8s` delays, and respects `Retry-After` headers on HTTP `429`.
- **Data Validation & Deduplication:** Enforces strict ISO dates, configured currencies, and finite positive non-Boolean rates (`DataValidationError`), ignoring identical duplicates and rejecting conflicting rates.
- **Missing-Date Handling & Forward Filling:** Builds a complete daily calendar per currency, forward-fills weekends and ECB holidays (`is_filled=True`), and preserves leading missing dates without inventing rates (`is_available=False`, `rate=None`).
- **Daily Percentage-Change Calculation:** Computes day-over-day percentage changes strictly between consecutive real trading-day observations.
- **Movement Classification:** Categorizes each row as `Big Move`, `Notable`, `Stable`, `No History`, `Filled`, or `Unavailable`.
- **Atomic CSV & JSON Output:** Saves processed datasets safely using `csv.DictWriter` and standard `json.dump(..., allow_nan=False)`, with separate JSON storage for rejected records when provided.
- **Business Analysis & Reporting:** Computes six financial and data-quality analyses and writes `report.md`.
- **Pipeline Metrics & Logging:** Tracks private execution metrics (`DataPipeline`) and logs timestamped events to both console and `logs/pipeline.log`.

---

## Technology Stack

- **Python 3.12** (compatible with Python 3.10+)
- **`requests`** — HTTP client for Frankfurter API calls
- **`python-dotenv`** — `.env` configuration loading
- **Python Standard Library:** `abc`, `csv`, `datetime`, `email.utils`, `json`, `logging`, `math`, `os`, `statistics`, `sys`, `tempfile`, `time`
- **Data Source:** [Frankfurter API](https://api.frankfurter.dev/v1) (`https://api.frankfurter.dev/v1`)

> Note: This project intentionally uses Core Python lists, dictionaries, loops, and standard-library modules instead of NumPy or Pandas.

---

## Project Architecture

The application follows an **Extract → Transform → Load → Analyze** architecture orchestrated by `main.py`:

```mermaid
flowchart LR
    CFG["src/config.py (.env)"] --> MAIN["main.py"]
    MAIN --> EXT["FrankfurterExtractor (src/extractors.py)"]
    EXT -->|Cache Hit or API GET| RAW["data/raw/*.json"]
    EXT -->|Raw Yearly Payloads| TR["ExchangeRateTransformer (src/transformers.py)"]
    TR -->|Cleaned & Classified Rows| LD["ExchangeRateLoader (src/loaders.py)"]
    LD --> CSV["data/processed/exchange_rates.csv"]
    LD --> JSON["data/processed/exchange_rates.json"]
    LD -.->|Optional Rejected Rows| REJ["data/rejected/rejected_records.json"]
    JSON --> REP["src/report.py"]
    REP --> RMD["report.md"]
```

### Module Responsibilities

| Module | Role |
| :--- | :--- |
| `main.py` | Entry point; loads `.env` config, initializes logging, wires ETL adapters into `DataPipeline`, runs the pipeline inside a context manager, generates `report.md`, and prints run metrics. |
| `explore.py` | Standalone Milestone 2 warm-up script demonstrating HTTP `GET` (Frankfurter `/currencies`) and `POST` (`jsonplaceholder.typicode.com/posts`). |
| `src/config.py` | Loads and validates `.env` configuration (`BASE_CURRENCY`, `TARGETS`, `USE_CACHE`, `START_DATE`, `REQUEST_TIMEOUT`, `API_BASE_URL`). |
| `src/exceptions.py` | Defines custom exceptions: `UnknownCurrencyError`, `APIExtractionError`, and `DataValidationError`. |
| `src/extractors.py` | Handles `/currencies` validation, `year_windows()`, raw JSON caching, HTTP `429` / `5xx` retries, and historical API fetching. |
| `src/transformers.py` | Flattens nested API payloads, validates records, filters date ranges, deduplicates, builds full calendars, forward-fills gaps, computes daily `%` change, and classifies movements. |
| `src/models.py` | Implements the `ExchangeRate` domain class with `@property` validation, `inverse`, `__eq__`, `__repr__`, `from_api()`, and `pct_change()`. |
| `src/loaders.py` | Computes `inverse_rate`, validates availability/inverse consistency, deduplicates by key, and atomically writes processed CSV/JSON and rejected JSON files. |
| `src/pipeline.py` | Defines abstract base classes (`BaseExtractor`, `BaseTransformer`, `BaseLoader`), concrete adapters, `ChainedTransformer`, and `DataPipeline` with dependency injection, private `__metrics`, and context manager support. |
| `src/report.py` | Runs the six financial/data-quality analyses, optionally fetches/caches the direct `USD -> JPY` rate, and writes `report.md`. |

---

## Project Structure

```text
Currency Exchange Rate Tracker/
│
├── .env.example                # Safe configuration template
├── .gitignore                  # Excludes .env, caches, generated data, and logs
├── main.py                     # Main ETL + report entry point
├── explore.py                  # Standalone GET/POST API exploration script
├── report.md                   # Generated financial analysis report
├── requirements.txt            # External dependencies (requests, python-dotenv)
│
├── design/
│   ├── decomposition.md        # 4-level project decomposition tree
│   ├── pseudocode.md           # Daily % change & classification pseudocode
│   ├── flowchart.md            # End-to-end Mermaid flowchart
│   └── api_exploration.md      # API concepts and endpoint findings
│
├── src/
│   ├── __init__.py
│   ├── config.py               # Environment loading & validation
│   ├── exceptions.py           # Custom exception classes
│   ├── extractors.py           # API client, caching, and retry logic
│   ├── transformers.py         # Flattening, gap-filling, and classification
│   ├── models.py               # ExchangeRate domain model
│   ├── loaders.py              # Atomic CSV, JSON, and rejected-record writers
│   ├── pipeline.py             # Abstract ETL bases, adapters, and DataPipeline
│   └── report.py               # Six business analyses and Markdown reporting
│
├── data/
│   ├── raw/                    # Cached raw API JSON responses (gitignored)
│   ├── processed/              # exchange_rates.csv & exchange_rates.json (gitignored)
│   └── rejected/               # Rejected records JSON when supplied (gitignored)
│
├── logs/                       # pipeline.log (gitignored)
│
└── tests/
    └── test_pipeline.py        # Plain assert test suite
```

*(A local `.env` file is created from `.env.example` during setup and is ignored by Git.)*

---

## API Information

- **Provider:** Frankfurter API (`https://api.frankfurter.dev/v1`), publishing European Central Bank (ECB) working-day reference rates. No API key or sign-up is required.
- **Currency Catalog Endpoint:** `GET /v1/currencies`
  - Returns all supported 3-letter currency codes and names (`30` currencies).
  - Used before historical extraction to verify `BASE_CURRENCY` and all `TARGETS`.
- **Historical Time-Series Endpoint:** `GET /v1/{start_date}..{end_date}?base=INR&symbols=USD,EUR,GBP,JPY,AUD,SGD`
  - Fetches one calendar year at a time via `year_windows(start_date, end_date)` so large multi-year requests stay manageable, cache cleanly per year, and respect partial start/end years.
  - Note: Because January 1 is an ECB holiday, Frankfurter may include the last working day of the preceding year (for example, `2020-12-31` in the `2021` chunk). The transformer filters dates before `START_DATE` and deduplicates cross-year overlap.
- **Direct Cross-Rate Endpoint:** `GET /v1/latest?base=USD&symbols=JPY` (or `/{YYYY-MM-DD}?base=USD&symbols=JPY`)
  - Used by `fetch_direct_usd_jpy_rate()` in `src/report.py` for Analysis 5.
- **Caching Strategy:** Raw JSON responses are stored in `data/raw/` (`currencies.json`, `rates_{BASE}_{START}_{END}.json`, and `cross_rate_USD_JPY_latest_{END}.json`) so repeated runs with `USE_CACHE=true` avoid redundant network requests.

---

## Configuration

Settings are read from `.env` by `src/config.py` using `python-dotenv`. Use `.env.example` as your template (never commit `.env` or put secrets into `.env.example`):

```env
API_BASE_URL=https://api.frankfurter.dev/v1
BASE_CURRENCY=INR
TARGETS=USD,EUR,GBP,JPY,AUD,SGD
START_DATE=2021-01-01
USE_CACHE=true
REQUEST_TIMEOUT=10
```

| Variable | Required | Default in `config.py` | Description |
| :--- | :---: | :--- | :--- |
| `API_BASE_URL` | No | `https://api.frankfurter.dev/v1` | Base URL for Frankfurter API requests. |
| `BASE_CURRENCY` | Yes | — | Base currency code (`INR`). |
| `TARGETS` | Yes | — | Comma-separated list of target currency codes (`USD,EUR,GBP,JPY,AUD,SGD`). |
| `START_DATE` | No | `2021-01-01` | Inclusive start date (`YYYY-MM-DD`). `end_date` is set automatically to `date.today()`. |
| `USE_CACHE` | Yes | — | Boolean flag (`true`/`false`, `1`/`0`, `yes`/`no`) enabling offline cache reads. |
| `REQUEST_TIMEOUT` | No | `10` | Positive integer timeout (seconds) for HTTP requests. |

---

## Installation and Setup (Windows PowerShell)

1. **Clone the repository:**
   ```powershell
   git clone <your-repository-url>
   ```
2. **Navigate to the project folder:**
   ```powershell
   cd "Currency Exchange Rate Tracker"
   ```
3. **Create a virtual environment:**
   ```powershell
   python -m venv .venv
   ```
4. **Activate the virtual environment:**
   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```
5. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```
6. **Create `.env` from `.env.example`:**
   ```powershell
   Copy-Item .env.example .env
   ```

---

## Running the Project

- **Run the API warm-up script (optional learning demo):**
  ```powershell
  python explore.py
  ```
- **Run the complete ETL pipeline and generate `report.md`:**
  ```powershell
  python main.py
  ```
  `main.py` extracts raw payloads (using cache when `USE_CACHE=true`), transforms and gap-fills all calendar dates, writes `data/processed/exchange_rates.csv` and `data/processed/exchange_rates.json`, runs all six analyses, writes `report.md`, and prints a summary of metrics.

---

## Data Processing Logic

`src/transformers.py` processes raw yearly JSON payloads through seven sequential stages:

1. **Flattening (`flatten_api_responses`):** Converts nested `{date: {currency: rate}}` payloads into flat dictionaries containing `date` (`datetime.date`), `base_currency`, `target_currency`, and `rate`, without mutating the raw input.
2. **Validation (`validate_records`):** Verifies strict `YYYY-MM-DD` dates, matching `base_currency`, membership in `TARGETS`, and numeric, finite, strictly positive, non-Boolean rates (`DataValidationError` on failure).
3. **Date Filtering (`filter_by_date_range`):** Keeps records strictly within `[start_date, end_date]`, dropping prior-year holiday boundary dates returned by Frankfurter (such as `2020-12-31`).
4. **Duplicate Removal (`deduplicate_records`):** Uses `(date, base_currency, target_currency)` as the unique key. Identical duplicates are ignored; conflicting rates for the same key raise `DataValidationError`.
5. **Calendar Generation & Forward Filling (`fill_missing_dates`):** Generates every calendar day from `start_date` to `end_date` per target currency.
6. **Daily Percentage Change (`calculate_percentage_change`):** Computes `((current_rate - previous_real_rate) / previous_real_rate) * 100` using consecutive **real** trading-day rates only (`previous_real_rate` never updates on filled or unavailable days).
7. **Movement Classification & Sorting (`classify_daily_movements`, `sort_records`):** Classifies rows using `TOLERANCE = 1e-9` for floating-point boundary precision, then sorts ascending by `(date, target_currency)`.

### Real vs. Filled vs. Unavailable Records

| Observation Type | `rate` | `is_available` | `is_filled` | `pct_change` | `classification` |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Real (First Trading Day)** | Observed `float` | `True` | `False` | `None` | `No History` |
| **Real (Subsequent Day)** | Observed `float` | `True` | `False` | Calculated `float` | `Big Move` (`>= 1.0%`), `Notable` (`>= 0.5%` and `< 1.0%`), or `Stable` (`< 0.5%`) |
| **Forward-Filled (Weekend/Holiday)** | Previous real `float` | `True` | `True` | `None` | `Filled` |
| **Leading Unavailable (No Prior Rate)** | `None` | `False` | `False` | `None` | `Unavailable` |

---

## Business Analysis

`src/report.py` implements six analyses on the processed dataset:

1. **INR Strengthening / Weakening (`analyze_inr_movement`):** Uses the first and last **real** observations per currency:
   `pct_change = ((end_rate - start_rate) / start_rate) * 100`.
   Because `INR` is the base currency, a positive percentage change means `1 INR` buys more foreign currency (**Strengthened**), while a negative change means **Weakened**. Results are ranked from highest to lowest percentage change.
2. **Currency Volatility (`analyze_volatility`):** Computes **sample standard deviation** (`statistics.stdev`, `n - 1` denominator) of daily `pct_change` values per currency, excluding `Filled`, `Unavailable`, and `No History` rows. Requires at least `2` valid observations; otherwise reports insufficient data.
3. **Big Move Days Per Year (`analyze_big_moves_per_year`):** Counts real observations (`is_available=True`, `is_filled=False`) classified as `Big Move`, grouped by `target_currency` and calendar year derived from `date`.
4. **Best & Worst USD Conversion Days (`analyze_best_usd_conversion`):** Evaluates the 12 calendar months ending on `end_date`'s month using real `USD` observations only:
   `usd_received = 100000 * INR_to_USD_rate`.
   Identifies the best date, worst date, and dollar spread per month, or reports `No real USD observations` if a month lacks data.
5. **USD–JPY Cross-Rate Comparison (`analyze_usd_jpy_cross_rate`):** Computes `JPY per USD = (JPY per INR) / (USD per INR)` using real observations on the **exact same date** returned by `/latest?base=USD&symbols=JPY`, reporting absolute and percentage differences (or `no_matching_date` if that date is missing).
6. **Gap-Filled Calendar Summary (`analyze_gap_filling`):** Reports total, real, forward-filled, and unavailable record counts and percentages (denominator: total processed records), plus distinct calendar dates with at least one filled row (denominator: total distinct calendar dates).

---

## Output Files

| File | Location | Purpose & Schema |
| :--- | :--- | :--- |
| `exchange_rates.csv` | `data/processed/exchange_rates.csv` | UTF-8 CSV written via `csv.DictWriter` with columns: `date`, `base_currency`, `target_currency`, `rate`, `inverse_rate`, `is_filled`, `is_available`, `pct_change`, `classification`. `None` values are written as empty cells. |
| `exchange_rates.json` | `data/processed/exchange_rates.json` | Indented standard JSON (`allow_nan=False`) containing the same sorted records with ISO date strings (`YYYY-MM-DD`) and JSON `null` for `None`. |
| `rejected_records.json` | `data/rejected/rejected_records.json` | Created when `rejected_records` are passed to `ExchangeRateLoader` / `save_outputs()`, preserving original fields and a `reason` string. |
| `report.md` | `report.md` | Markdown report containing formatted tables and answers for all six business analyses. |

---

## Testing

All tests are written using **plain Python `assert` statements** (without `pytest` or `unittest`) in `tests/test_pipeline.py`. All HTTP calls and filesystem writes in tests use mocked responses and temporary directories so tests run completely offline without touching live data.

Run the full test suite:

```powershell
python tests/test_pipeline.py
```

The suite covers Parts 1–7: `.env` config parsing, custom exceptions, `year_windows()`, currency catalog validation, retries (`2s`/`4s`/`8s` and `Retry-After`), cache hits/misses/corruption, flattening, record validation, deduplication, calendar gap-filling, floating-point classification tolerance, `ExchangeRate` methods and overflow handling, atomic CSV/JSON loading, `ChainedTransformer`, `DataPipeline` metrics and failure handling, and all six business analyses.

---

## Sample Results

Results below are excerpted from `report.md` for the run covering `2021-01-01` to `2026-12-14` (latest ECB observation `2026-12-11`; actual numbers vary with the latest available API data and configured date range):

- **Pipeline Summary:** `9,180` raw entries extracted → `9,144` unique real observations (`6` pre-start `2020-12-31` entries filtered + `30` cross-year boundary duplicates removed) + `3,882` forward-filled rows = `13,026` valid records + `18` leading unavailable rows (`2021-01-01` to `2021-01-03`) = **`13,044` total processed records** (`2,174` calendar days × `6` currencies).
- **INR Movement (`2021-01-04` to `2026-12-11`):** Strengthened against `JPY` (`+23.68%`); weakened against `AUD` (`-6.64%`), `EUR` (`-10.21%`), `GBP` (`-16.84%`), `USD` (`-20.99%`), and `SGD` (`-22.26%`).
- **Most Volatile Currency:** `JPY` (`0.6240%` daily sample standard deviation across `1,523` observations).
- **USD → JPY Cross Rate (`2026-12-11`):** Derived `161.2015` vs. Direct API `161.2000` (`0.001479 JPY` / `+0.0009%` difference).
- **Gap Filling:** `3,882` forward-filled rows (`29.76%` of `13,044` records) across `647` of `2,174` calendar dates (`29.76%`).

---

## Error Handling and Troubleshooting

- **Missing dependencies (`ModuleNotFoundError`):** Activate `.venv` and run `pip install -r requirements.txt`.
- **Invalid or missing `.env` configuration (`ValueError`):** Ensure `.env` exists and defines valid `BASE_CURRENCY`, `TARGETS`, boolean `USE_CACHE`, positive integer `REQUEST_TIMEOUT`, and `START_DATE <= today`.
- **Unsupported currency code (`UnknownCurrencyError`):** Raised before any time-series request if `BASE_CURRENCY` or any code in `TARGETS` is missing from Frankfurter's `/currencies` catalog.
- **API, rate-limit, or corrupted-cache failures (`APIExtractionError`):** Raised when HTTP `429`/network/`5xx` retries (`2s`, `4s`, `8s`) are exhausted, when the API returns `4xx` or malformed JSON, or when an existing file in `data/raw/` is corrupted or missing required keys (delete the corrupted cache file and re-run with `USE_CACHE=true` to refresh it).
- **Invalid or conflicting records (`DataValidationError`):** Raised during transformation or loading if a rate is `<= 0`, non-finite, Boolean, inconsistent with `inverse_rate`, or has conflicting duplicate values for the same `(date, base_currency, target_currency)`.
- **Unavailable / insufficient analysis data:** Leading dates without prior rates stay `Unavailable` (`rate=None`), volatility requires `>= 2` observations, and missing cross-rate dates report `no_matching_date` instead of substituting unrelated dates.

---

## Limitations and Future Improvements

### Current Limitations
- **Validation fails fast instead of auto-quarantining:** `transform_exchange_rates()` raises `DataValidationError` on invalid records rather than splitting them into a rejected list automatically, so `main.py` passes `rejected_records=None` to `ExchangeRateLoader`.
- **Standalone `ExchangeRate` model:** `ExchangeRate` is implemented and unit-tested in `src/models.py`, while `transformers.py` and `loaders.py` operate directly on Core Python dictionaries during pipeline runs.
- **Full-year re-fetches for current year:** Changing `end_date` on a new calendar day creates a new cache file for the current year (`rates_INR_2026-01-01_<today>.json`) rather than fetching only incremental days since the previous run.

### Possible Future Improvements
- Route invalid flattened records into a `(valid_records, rejected_records)` pipeline result so `main.py` populates `data/rejected/rejected_records.json` automatically during live runs.
- Add incremental state tracking (`data/state.json`) to fetch only dates newer than the last completed run.
- Add an optional interactive currency converter CLI or SQLite export.

---

## Conclusion

The Currency Exchange Rate Tracker demonstrates a complete, beginner-friendly Core Python data engineering workflow covering REST API integration, defensive error handling and retries, offline caching, calendar normalization and gap-filling, object-oriented ETL orchestration with dependency injection and private metrics, atomic file persistence, automated plain-`assert` testing, and reproducible financial reporting.
