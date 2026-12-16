# Project Workflow Pseudocode

This pseudocode summarizes the end-to-end logic of the Currency Exchange Rate Tracker without tying it to Python syntax.

```text
ALGORITHM RunCurrencyTracker

1. CONFIGURATION & LOGGING
   LOAD API_BASE_URL, BASE_CURRENCY, TARGETS, START_DATE, USE_CACHE, REQUEST_TIMEOUT from .env
   SET END_DATE = today
   IF any required setting is missing OR START_DATE > END_DATE THEN
       RAISE configuration error and STOP
   END IF
   INITIALIZE console and file logging (logs/pipeline.log)

2. EXTRACTION (YEAR-WISE + CACHED)
   IF USE_CACHE is true AND cached currencies.json exists THEN
       LOAD catalog from data/raw/currencies.json
   ELSE
       FETCH /currencies with timeout and retries (2s, 4s, 8s; respect Retry-After on HTTP 429)
       SAVE raw catalog to data/raw/currencies.json
   END IF

   IF BASE_CURRENCY or any code in TARGETS is missing from catalog THEN
       RAISE UnknownCurrencyError and STOP before any historical request
   END IF

   SPLIT [START_DATE, END_DATE] into calendar-year windows
   FOR EACH (window_start, window_end) DO
       IF USE_CACHE is true AND yearly cache file exists THEN
           LOAD raw JSON from cache
       ELSE
           FETCH /{window_start}..{window_end} with base and symbols params
           SAVE raw JSON to data/raw/
       END IF
       APPEND yearly payload to raw_payloads
   END FOR

3. TRANSFORMATION & BUSINESS RULES
   FLATTEN raw_payloads into daily rows (date, base_currency, target_currency, rate)
   VALIDATE each row (valid date, configured currencies, finite positive non-boolean rate):
       - Valid rows -> valid_records
       - Invalid rows -> rejected_records with reason
   FILTER valid_records to [START_DATE, END_DATE]
   DEDUPLICATE by (date, base_currency, target_currency):
       - Identical duplicate -> ignore
       - Conflicting rate -> RAISE DataValidationError

   IF no valid in-range records remain THEN
       SAVE rejected_records to data/rejected/rejected_records.json
       RAISE DataValidationError and STOP
   END IF

   FOR EACH target currency in chronological date order (START_DATE to END_DATE) DO
       IF real observation exists on this date THEN
           rate = observed_rate; is_filled = False; is_available = True
           IF previous_real_rate is NULL THEN
               pct_change = NULL; classification = "No History"
           ELSE
               pct_change = ((rate - previous_real_rate) / previous_real_rate) * 100
               abs_change = ABS(pct_change)
               IF abs_change >= 1.0 - 1e-9 THEN classification = "Big Move"
               ELSE IF abs_change >= 0.5 - 1e-9 THEN classification = "Notable"
               ELSE classification = "Stable"
           END IF
           SET previous_real_rate = rate
       ELSE IF previous_real_rate exists THEN
           rate = previous_real_rate; is_filled = True; is_available = True
           pct_change = NULL; classification = "Filled"
           // previous_real_rate stays unchanged
       ELSE
           rate = NULL; is_filled = False; is_available = False
           pct_change = NULL; classification = "Unavailable"
       END IF
   END FOR
   SORT records by (date, target_currency)

4. LOADING & REPORTING
   COMPUTE inverse_rate = 1 / rate (when rate is not NULL)
   WRITE processed records atomically to exchange_rates.csv and exchange_rates.json
   WRITE rejected_records to rejected_records.json
   RUN the 6 analyses (INR ranking, stdev volatility, Big Moves/year, best/worst USD,
       USD->JPY cross-rate vs /latest, and gap-filling summary)
   WRITE report.md and PRINT pipeline metrics
```
