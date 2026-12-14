# Currency Exchange Rate Tracker — Overall Project Flowchart

This flowchart illustrates the complete end-to-end execution flow of the **Currency Exchange Rate Tracker** pipeline using **Core Python**, `requests`, and `python-dotenv` (with no NumPy or Pandas).

- **Ovals (`([...])`)**: Program start and end points
- **Rectangles (`[...]`)**: Processing steps
- **Diamonds (`{...}`)**: Decision branches
- **Arrows (`-->`)**: Control and error-handling flow

```mermaid
flowchart TD
    START(["Start Program"]) --> INIT_LOG["Initialize logging (console and log file)"]
    INIT_LOG --> LOAD_ENV["Load .env config via python-dotenv: base INR, targets USD EUR GBP JPY AUD SGD, 2021-01-01 to today, USE_CACHE"]
    LOAD_ENV --> DEC_CFG_VALID{"Is configuration valid?"}

    DEC_CFG_VALID -->|No| LOG_CFG_ERR["Log configuration error details"]
    LOG_CFG_ERR --> LOG_METRICS_FAIL["Log failure metrics and error summary"]
    LOG_METRICS_FAIL --> END_FAIL(["End Program (Failed)"])

    DEC_CFG_VALID -->|Yes| DEC_CURR_CACHE{"Is USE_CACHE=true and valid cached /currencies catalog exists?"}
    DEC_CURR_CACHE -->|Yes| LOAD_CURR_CACHE["Load supported /currencies catalog from cache without API request"]
    LOAD_CURR_CACHE --> CHECK_CURR
    DEC_CURR_CACHE -->|No| FETCH_CURR_API["Fetch /currencies catalog via requests (with retry/timeout) and save to cache"]
    FETCH_CURR_API --> CHECK_CURR

    CHECK_CURR["Validate all target currencies against supported catalog"]
    CHECK_CURR --> DEC_CURR_VALID{"Are ALL target currencies valid and supported?"}

    DEC_CURR_VALID -->|No| RAISE_CURR_ERR["Raise UnknownCurrencyError and stop before any historical time-series API requests"]
    RAISE_CURR_ERR --> LOG_METRICS_FAIL

    DEC_CURR_VALID -->|Yes| SPLIT_YEARS["Split date range (2021-01-01 to today) into yearly chunks"]
    SPLIT_YEARS --> NEXT_YEAR{"More years left to process?"}

    NEXT_YEAR -->|Yes| DEC_USE_CACHE{"Is USE_CACHE=true?"}
    DEC_USE_CACHE -->|Yes| DEC_CACHE_EXISTS{"Valid cache file exists for this year?"}
    DEC_CACHE_EXISTS -->|Yes| LOAD_CACHE["Load raw JSON from cache without API request"]
    LOAD_CACHE --> COLLECT_YEAR["Append yearly JSON payload to raw dataset"]
    COLLECT_YEAR --> NEXT_YEAR

    DEC_CACHE_EXISTS -->|No| CALL_API["Fetch missing year data from Frankfurter API via requests with timeout"]
    DEC_USE_CACHE -->|No| CALL_API

    CALL_API --> DEC_API_OK{"HTTP 200 OK and valid JSON?"}
    DEC_API_OK -->|Yes| SAVE_CACHE["Save fetched raw JSON response to cache"]
    SAVE_CACHE --> COLLECT_YEAR

    DEC_API_OK -->|No| DEC_RETRYABLE{"HTTP 429, 5xx, or timeout error?"}
    DEC_RETRYABLE -->|No| LOG_API_ERR["Log non-retryable API or invalid response error"]
    LOG_API_ERR --> LOG_METRICS_FAIL

    DEC_RETRYABLE -->|Yes| DEC_RETRIES{"Retries remaining?"}
    DEC_RETRIES -->|Yes| WAIT_RETRY["Wait via Retry-After header for HTTP 429, or backoff delays of 2s, 4s, 8s (time.sleep)"]
    WAIT_RETRY --> CALL_API
    DEC_RETRIES -->|No| LOG_API_ERR

    NEXT_YEAR -->|No| FLATTEN["Flatten nested JSON into list of dicts (date, target_currency, rate) using Core Python loops"]
    FLATTEN --> NEXT_REC{"More flattened records to validate?"}

    NEXT_REC -->|Yes| DEC_REC_VALID{"Required fields present, valid date, positive numeric rate?"}
    DEC_REC_VALID -->|Yes| ADD_VALID["Append record to valid records list"]
    ADD_VALID --> NEXT_REC
    DEC_REC_VALID -->|No| ADD_REJECTED["Append record and rejection reason to rejected list"]
    ADD_REJECTED --> NEXT_REC

    NEXT_REC -->|No| SAVE_REJECTED["Save rejected records with reasons to rejected JSON"]
    SAVE_REJECTED --> DEC_ANY_VALID{"Any valid records remaining?"}
    DEC_ANY_VALID -->|No| LOG_NO_DATA["Log error: no valid records available to process"]
    LOG_NO_DATA --> LOG_METRICS_FAIL

    DEC_ANY_VALID -->|Yes| SORT_RECS["Sort valid records chronologically by target_currency and date using sorted and lambda"]
    SORT_RECS --> GAP_FILL["Generate full calendar dates via datetime; forward-fill gaps via dicts (is_filled = True); keep leading missing dates with no prior rate as rate = NULL (unavailable)"]
    GAP_FILL --> MORE_ROWS{"More target_currency-date rows to classify?"}

    MORE_ROWS -->|Yes| LOOP_ROW["Read next chronological row for current currency"]
    LOOP_ROW --> DEC_UNAVAIL{"Is rate == NULL (leading unavailable date)?"}

    DEC_UNAVAIL -->|Yes| MARK_UNAVAIL["Set pct_change = NULL, classification = Unavailable; exclude from pct_change and financial analysis"]
    MARK_UNAVAIL --> MORE_ROWS

    DEC_UNAVAIL -->|No| DEC_FILLED{"Is is_filled == True?"}

    DEC_FILLED -->|Yes| MARK_FILLED["Set pct_change = NULL, classification = Filled; keep previous_real_rate unchanged"]
    MARK_FILLED --> MORE_ROWS

    DEC_FILLED -->|No| DEC_FIRST{"Is previous_real_rate == NULL (first real trading day)?"}
    DEC_FIRST -->|Yes| MARK_NO_HIST["Set pct_change = NULL, classification = No history; set previous_real_rate = rate"]
    MARK_NO_HIST --> MORE_ROWS

    DEC_FIRST -->|No| CALC_PCT["Compute pct_change vs previous_real_rate and abs_change; update previous_real_rate = rate"]
    CALC_PCT --> DEC_BIG{"abs_change >= 1.0%?"}
    DEC_BIG -->|Yes| MARK_BIG["Set classification = Big move"]
    MARK_BIG --> MORE_ROWS

    DEC_BIG -->|No| DEC_NOTABLE{"abs_change >= 0.5%?"}
    DEC_NOTABLE -->|Yes| MARK_NOTABLE["Set classification = Notable"]
    MARK_NOTABLE --> MORE_ROWS
    DEC_NOTABLE -->|No| MARK_STABLE["Set classification = Stable"]
    MARK_STABLE --> MORE_ROWS

    MORE_ROWS -->|No| SAVE_PROCESSED["Deduplicate by key and save processed records to CSV (csv.DictWriter) and JSON (json.dump)"]
    SAVE_PROCESSED --> AN1

    subgraph ANALYSES ["Business Analyses (Core Python and statistics.stdev)"]
        AN1["1. Calculate INR weakening or strengthening against each currency since 2021-01-01 and rank (excluding unavailable rows)"]
        AN2["2. Check >= 2 valid real daily pct_change values exist; compute volatility via statistics.stdev or report insufficient data"]
        AN3["3. Count Big move days per currency per year"]
        AN4["4. Find best and worst USD conversion days for INR 100,000 in each of last 12 months"]
        AN5["5. Calculate USD-to-JPY cross rate from INR data and compare with direct API rate on the exact same date"]
        AN6["6. Count total gap-filled calendar days and their percentage of all rows"]
        AN1 --> AN2 --> AN3 --> AN4 --> AN5 --> AN6
    end

    AN6 --> GEN_REPORT["Generate final report (report.md)"]
    GEN_REPORT --> LOG_METRICS_OK["Log execution metrics (counts, duration, status)"]
    LOG_METRICS_OK --> END_OK(["End Program (Success)"])
```

---

## Stage Explanations

1. **Program Start & Logging Initialization:** Starts execution and configures console and file logging so every stage, metric, and error is recorded.
2. **Configuration Loading & Validation:** Uses `python-dotenv` to load `.env` settings (`INR` base, six target currencies `USD`, `EUR`, `GBP`, `JPY`, `AUD`, `SGD`, `2021-01-01` to current date, `USE_CACHE`, timeouts, retries) and verifies all settings are valid.
3. **Currency Catalog Caching & Strict Validation:** Checks whether `USE_CACHE=true` and a valid cached `/currencies` catalog exists; if so, loads it without an API call, otherwise fetches and caches `/currencies`. Every target currency is then validated against that catalog. If **any** target currency is invalid or unsupported, the program immediately raises `UnknownCurrencyError`, logs the failure, and exits before making any historical time-series API requests.
4. **Year-by-Year Extraction, Caching & Retries:** Splits `2021-01-01` to today into yearly chunks. If `USE_CACHE=true` and a valid cache file exists for a year, it loads the JSON from cache without any API request. If `USE_CACHE=false` or the cache file is missing, it fetches the missing year from the Frankfurter API via `requests` (handling HTTP `429` via `Retry-After` and retry backoff delays of `2`, `4`, and `8` seconds) and caches the raw response.
5. **Flattening & Record Validation:** Converts nested API JSON into a flat Core Python list of dictionaries (`date`, `target_currency`, `rate`), checks required fields and positive rates, and separates invalid records with rejection reasons into rejected JSON storage.
6. **Chronological Sorting & Calendar Gap-Filling:** Sorts valid records by `target_currency` and `date` with `sorted()` and `lambda`, builds a full calendar date sequence using `datetime`, and forward-fills missing weekend/holiday rates (`is_filled = True`). Leading missing dates with no previous exchange rate keep `rate = NULL` (no rate is invented) and are marked unavailable.
7. **Daily Percentage Change & Movement Classification:** Iterates chronologically per currency. Leading unavailable rows (`rate == NULL`) are labeled `Unavailable` (`pct_change = NULL`) and excluded from percentage-change calculations and financial analysis; gap-filled rows are labeled `Filled` (`pct_change = NULL`) and excluded from market classification; the first real day is labeled `No history`; subsequent real days compute `pct_change` against `previous_real_rate` and classify into `Big move`, `Notable`, or `Stable`.
8. **Processed Data Storage:** Deduplicates records by key and writes clean outputs (using `target_currency` in the final processed schema) to CSV (`csv.DictWriter`) and JSON (`json.dump`).
9. **Six Business Analyses:** Excludes unavailable leading rows (`rate == NULL`) and uses Core Python loops, dictionaries, `sorted()`, and `statistics.stdev()` to answer all six required questions:
   - INR weakening/strengthening against each currency since `2021-01-01` (ranked).
   - Most volatile currency using `statistics.stdev()`, verifying at least 2 valid daily percentage changes exist first (or reporting insufficient data).
   - `Big move` days per currency per year.
   - Best and worst USD conversion days for ₹1,00,000 in each of the last 12 months.
   - USD-to-JPY cross-rate calculation from INR data compared with a direct API rate on the exact same date.
   - Total gap-filled calendar days and their percentage of all rows.
10. **Final Report, Metrics & Program End:** Generates `report.md`, logs final execution metrics (extracted, valid, rejected, filled, loaded counts, and run duration), and exits cleanly.

---

## Key Decision Branches

- **Currency Catalog Cache Check (`Is USE_CACHE=true and valid cached /currencies catalog exists?`):** Avoids an unnecessary `/currencies` API request when caching is enabled and a valid catalog is already stored locally.
- **Strict All-or-Nothing Currency Validation (`Are ALL target currencies valid and supported?`):** Rejects any invalid currency code immediately by raising `UnknownCurrencyError` and stopping execution before any historical time-series API requests.
- **Yearly Cache Check (`Is USE_CACHE=true?` -> `Valid cache file exists for this year?`):** Guarantees zero unnecessary API calls when `USE_CACHE=true` and cache files are present, while fetching and caching missing years automatically when cache files do not exist.
- **API Error & Retry Branch (`HTTP 429, 5xx, or timeout error?` / `Retries remaining?`):** Separates temporary rate-limit or network failures (which wait using `Retry-After` for HTTP `429` or backoff delays of `2`, `4`, and `8` seconds) from non-retryable `4xx` or invalid JSON errors (which log and fail cleanly).
- **Record Validation (`Required fields present, valid date, positive numeric rate?`):** Quarantines malformed records into rejected storage with clear reasons rather than crashing the pipeline on a single bad row.
- **Leading Unavailable Check (`Is rate == NULL?`):** Keeps leading calendar dates that have no prior rate as `rate = NULL` (`Unavailable`) without inventing synthetic rates, excluding them from percentage-change math and financial analysis.
- **Gap-Filled Exclusion (`Is is_filled == True?`):** Routes synthetic weekend/holiday rows to `Filled` (`pct_change = NULL`) without updating `previous_real_rate`, ensuring they are never classified as `Big move`, `Notable`, or `Stable`.
- **First Trading Day vs. Movement Thresholds (`Is previous_real_rate == NULL?` / `abs_change >= 1.0%` / `>= 0.5%`):** Marks the first real observation as `No history` and applies exact boundary rules only when a previous real trading rate exists.
