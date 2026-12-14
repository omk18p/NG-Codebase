# Milestone 2: API Exploration Notes — Currency Exchange Rate Tracker

This document summarizes foundational HTTP/API concepts, live endpoint exploration of the **Frankfurter API** (`https://api.frankfurter.dev/v1`), response structure examples using Core Python dictionaries, and key technical findings for the **Currency Exchange Rate Tracker** project.

**Project Currency Configuration:**
- **Base Currency:** `INR` (Indian Rupee)
- **Target Currencies (`TARGETS=USD,EUR,GBP,JPY,AUD,SGD`):** `USD` (US Dollar), `EUR` (Euro), `GBP` (British Pound), `JPY` (Japanese Yen), `AUD` (Australian Dollar), and `SGD` (Singapore Dollar)

---

## Task 1: Understanding APIs and HTTP (Beginner Guide)

### 1. What is an API?
An **API (Application Programming Interface)** is a structured way for two software programs to talk to each other. Instead of opening a website in a browser and reading numbers manually, our Python script sends a request to a server and receives structured data back.
- **Project example:** Our Python script asks the Frankfurter API for historical `INR` exchange rates instead of someone copying numbers from a financial website every day.

### 2. What is a REST API?
A **REST (Representational State Transfer) API** is a common style of web API that works over standard HTTP URLs. Each URL represents a resource (such as supported currencies or exchange rates on a date), and standard HTTP methods (`GET`, `POST`, etc.) describe what action to perform.
- **Project example:** Frankfurter provides clean REST URLs such as `https://api.frankfurter.dev/v1/currencies` and `https://api.frankfurter.dev/v1/latest?base=INR`.

### 3. What are HTTP `GET` and `POST` Requests?
- **`GET` request:** Asks a server to **retrieve (read)** data without modifying anything on the server.
  - *Project example:* `requests.get("https://api.frankfurter.dev/v1/currencies")` fetches the dictionary of supported currencies.
- **`POST` request:** Sends new data to a server to **create** a resource or trigger an action.
  - *Warm-up example:* In `explore.py`, `requests.post("https://jsonplaceholder.typicode.com/posts", json=sample_post)` sends a title, body, and user ID to create a sample post on a test server. (Frankfurter itself is read-only, so our main tracker only uses `GET`.)

### 4. What are HTTP Status Codes?
An **HTTP status code** is a 3-digit number returned by the server telling us whether the request succeeded or why it failed:
- **`200 OK`:** The `GET` request succeeded and returned the requested data (e.g., Frankfurter returned exchange rates).
- **`201 Created`:** A `POST` request succeeded and created a new item (e.g., JSONPlaceholder `/posts` returned `201`).
- **`404 Not Found`:** The requested resource or currency code does not exist (e.g., requesting `symbols=XYZ` on Frankfurter returns `404` with `{"message":"not found"}`).
- **`422 Unprocessable Entity`:** The request syntax is understood, but the value is invalid (e.g., requesting an invalid date `2024-13-45` returns `422` with `{"message":"invalid date"}`).
- **`429 Too Many Requests`:** We sent too many requests too quickly; the pipeline must wait (checking `Retry-After` if present) and back off before retrying.
- **`5xx` (e.g., `500`, `502`, `503`):** Server-side temporary failure; safe to retry with backoff.

### 5. What is JSON?
**JSON (JavaScript Object Notation)** is a lightweight, human-readable text format for storing and exchanging structured data using key-value pairs (`{"USD": 0.012044}`) and lists. In Python, `response.json()` converts JSON text directly into standard Python `dict` and `list` objects.

### 6. What is an API Endpoint?
An **API endpoint** is a specific URL path on an API server where a particular kind of data can be accessed.
- **Project examples:** On base URL `https://api.frankfurter.dev/v1`, `/currencies` is the endpoint for currency names, and `/latest` is the endpoint for the most recent exchange rates.

### 7. What are Query Parameters?
**Query parameters** are optional `key=value` pairs added after a `?` in a URL (separated by `&`) to filter or customize what the API returns.
- **Project example:** In `/v1/2024-01-10?base=INR&symbols=USD,EUR`, `base=INR` sets Indian Rupee as the base currency and `symbols=USD,EUR` limits the response to US Dollars and Euros. (In `requests`, we pass them cleanly with `params={"base": "INR", "symbols": "USD,EUR"}`.)

### 8. Difference Between a Request and a Response
- **Request:** The message **our Python script sends** to the server (URL, HTTP method like `GET`, query parameters, headers, and optional body).
- **Response:** The message **the server sends back** to our script (HTTP status code like `200`, response headers like `Retry-After`, and the JSON payload).

---

## Task 2: Frankfurter API Endpoints Explored

All responses below were verified directly against `https://api.frankfurter.dev/v1` on `2026-12-14`.

### 1. `/v1/currencies`
- **Full URL:** `https://api.frankfurter.dev/v1/currencies`
- **Query Parameters:** None.
- **Status Code Observed:** `200`
- **What it returns:** A flat JSON object mapping each 3-letter ISO currency code supported by Frankfurter to its full English name (30 currencies total).
- **Sample Response (abbreviated for readability):**
  ```json
  {
    "AUD": "Australian Dollar",
    "BRL": "Brazilian Real",
    "CAD": "Canadian Dollar",
    "EUR": "Euro",
    "GBP": "British Pound",
    "INR": "Indian Rupee",
    "JPY": "Japanese Yen",
    "SGD": "Singapore Dollar",
    "USD": "United States Dollar",
    "ZAR": "South African Rand"
  }
  ```
- **Important Response Fields:** Each top-level key is a currency code (`str`), and its value is the currency's full name (`str`).
- **When we use it in our project:** At the very start of extraction (or loaded from cache when `USE_CACHE=true`) to validate every code in `TARGETS` before making any historical time-series requests.
- **Limitations / Special Behaviour:**
  - Frankfurter uses European Central Bank (ECB) reference rates, so **only 30 currencies** are listed as of `2026-12-14`.
  - **Unsupported-currency discovery (`AED` replaced by `AUD`):** Live exploration confirmed that `AED` (UAE Dirham) is **not** supported in `/v1/currencies` (it returned HTTP `404` `{"message":"not found"}` when queried). Therefore, **`AED` was replaced with `AUD` (Australian Dollar)**, which is verified in `/v1/currencies` (`"AUD": "Australian Dollar"`). Also, `BGN` (Bulgarian Lev) appears in `2024` historical data, but is absent from current `/v1/currencies` and `/v1/latest` after Bulgaria's transition to `EUR`.

### 2. `/v1/latest?base=INR`
- **Full URL:** `https://api.frankfurter.dev/v1/latest?base=INR`
- **Query Parameters:** `base=INR` (optional `symbols=...`).
- **Status Code Observed:** `200`
- **What it returns:** The most recently published ECB working-day exchange rates for `1.0` `INR` against all currently supported currencies.
- **Sample Response (abbreviated):**
  ```json
  {
    "amount": 1.0,
    "base": "INR",
    "date": "2026-12-11",
    "rates": {
      "AUD": 0.016561,
      "EUR": 0.01,
      "GBP": 0.0083505,
      "JPY": 1.7442,
      "SGD": 0.014024,
      "USD": 0.01082,
      "ZAR": 0.18906
    }
  }
  ```
- **Important Response Fields:** `amount` (`1.0`), `base` (`"INR"`), `date` (`"2026-12-11"`), and `rates` (dictionary of `currency -> float`).
- **When we use it in our project:** For Analysis Question 5 (`/latest?from=USD&to=JPY` or matching date cross-rate check) and verifying current rates.
- **Limitations / Special Behaviour:** Even when queried on Monday `2026-12-14`, `/latest` returned `"date": "2026-12-11"` (Friday) because the latest ECB update had not yet been published for that day.

### 3. `/v1/2024-01-10?base=INR`
- **Full URL:** `https://api.frankfurter.dev/v1/2024-01-10?base=INR`
- **Query Parameters:** `base=INR` (optional `symbols=...`).
- **Status Code Observed:** `200`
- **What it returns:** Exchange rates for `1.0` `INR` on the specific historical date `2024-01-10`.
- **Sample Response (abbreviated):**
  ```json
  {
    "amount": 1.0,
    "base": "INR",
    "date": "2024-01-10",
    "rates": {
      "AUD": 0.017973,
      "BGN": 0.021521,
      "EUR": 0.011004,
      "GBP": 0.0094656,
      "JPY": 1.7499,
      "SGD": 0.016035,
      "USD": 0.012044,
      "ZAR": 0.22463
    }
  }
  ```
- **Important Response Fields:** Same flat structure as `/latest`: `amount`, `base`, `date`, and `rates`.
- **When we use it in our project:** Useful for single-date verification or direct cross-rate lookups for a specific historical comparison date.
- **Limitations / Special Behaviour:** If you query a weekend or ECB holiday (for example, Saturday `2024-01-06`), Frankfurter returns HTTP `200` with the **previous working day's date** (`"date": "2024-01-05"`), not an error.

### 4. `/v1/2024-01-01..2024-12-31?base=INR`
- **Full URL:** `https://api.frankfurter.dev/v1/2024-01-01..2024-12-31?base=INR`
- **Query Parameters:** `base=INR` (optional `symbols=...`).
- **Status Code Observed:** `200`
- **What it returns:** A multi-day time series of exchange rates across the requested date range.
- **Sample Response (abbreviated):**
  ```json
  {
    "amount": 1.0,
    "base": "INR",
    "start_date": "2023-12-29",
    "end_date": "2024-12-31",
    "rates": {
      "2023-12-29": {
        "AUD": 0.017696,
        "EUR": 0.010881,
        "GBP": 0.0094565,
        "JPY": 1.7011,
        "SGD": 0.015877,
        "USD": 0.012024
      },
      "2024-01-02": {
        "AUD": 0.01769,
        "EUR": 0.010955,
        "GBP": 0.0094922,
        "JPY": 1.7055,
        "SGD": 0.015921,
        "USD": 0.012003
      }
    }
  }
  ```
- **Important Response Fields:** `amount`, `base`, `start_date`, `end_date`, and `rates` (a **nested** dictionary: `date_string -> {currency_code: rate}`).
- **When we use it in our project:** This is the primary endpoint for our year-by-year historical extractor (`2021` through the current date).
- **Limitations / Special Behaviour:**
  - Weekends and ECB holidays (such as `2024-01-01`, `2024-01-06`, `2024-01-07`) are **omitted** from `rates`.
  - When `2024-01-01` (an ECB holiday) was given as the start of the range, Frankfurter set `"start_date": "2023-12-29"` (the previous working day) and included `2023-12-29` in `rates`. Our transformer must filter/align to the target date window (`>= 2021-01-01`).

### 5. `/v1/2024-01-10?base=INR&symbols=USD,EUR`
- **Full URL:** `https://api.frankfurter.dev/v1/2024-01-10?base=INR&symbols=USD,EUR`
- **Query Parameters:** `base=INR`, `symbols=USD,EUR`.
- **Status Code Observed:** `200`
- **What it returns:** Exchange rates on `2024-01-10` filtered to only the requested `USD` and `EUR` currencies.
- **Exact Sample Response:**
  ```json
  {
    "amount": 1.0,
    "base": "INR",
    "date": "2024-01-10",
    "rates": {
      "EUR": 0.011004,
      "USD": 0.012044
    }
  }
  ```
- **Important Response Fields:** `amount`, `base`, `date`, and `rates` containing only `"EUR"` and `"USD"`.
- **When we use it in our project:** Filtering with `symbols=` reduces payload size when we only need our specific target currencies instead of all 30 currencies.
- **Limitations / Special Behaviour:**
  - **Verified `AUD` support example:** Querying `/v1/2024-01-10?base=INR&symbols=USD,AUD` returned HTTP `200` with:
    ```json
    {
      "amount": 1.0,
      "base": "INR",
      "date": "2024-01-10",
      "rates": {
        "AUD": 0.017973,
        "USD": 0.012044
      }
    }
    ```
    Similarly, `/v1/latest?base=INR&symbols=AUD` returned HTTP `200` with `{"amount": 1.0, "base": "INR", "date": "2026-12-11", "rates": {"AUD": 0.016561}}`.
  - **Silent omission of unsupported codes:** If you pass an unsupported code *alongside* a valid code (e.g., `symbols=USD,XYZ`), Frankfurter returns HTTP `200` and **silently omits** `XYZ` (`{"rates": {"USD": 0.01082}}`). That is why pre-validating against `/currencies` and raising `UnknownCurrencyError` is essential.

---

## Task 4: Understanding the API Response Structure (Core Python Dictionary Access)

### Single-Date Response vs. Time-Series Nested Dictionary

Consider this real sample response from `/v1/2024-01-01..2024-12-31?base=INR&symbols=USD` (abbreviated to two dates):

```json
{
  "amount": 1.0,
  "base": "INR",
  "start_date": "2023-12-29",
  "end_date": "2024-12-31",
  "rates": {
    "2023-12-29": {
      "USD": 0.012024
    },
    "2024-01-02": {
      "USD": 0.012003
    }
  }
}
```

In Python, after `data = response.json()`, `data` is a **nested dictionary** (dictionaries inside dictionaries):
1. **Outer dictionary (`data`):** Holds metadata (`"amount"`, `"base"`, `"start_date"`, `"end_date"`) and `"rates"`.
2. **Middle dictionary (`data["rates"]`):** Keys are date strings (like `"2024-01-02"`).
3. **Inner dictionary (`data["rates"]["2024-01-02"]`):** Keys are target currency codes (like `"USD"`), and values are `float` exchange rates (like `0.012003`).

### Simple Python Dictionary Access Examples

```python
# 1. Access the base currency from the outer dictionary
base_currency = data["base"]          # "INR"

# 2. Access a specific date's currency dictionary
day_rates = data["rates"]["2024-01-02"]  # {"USD": 0.012003}

# 3. Access a specific target currency's exchange rate on that date
usd_rate = data["rates"]["2024-01-02"]["USD"]  # 0.012003

# 4. Loop through all dates and target currencies to flatten into records
flat_records = []
for date_str, currency_dict in data["rates"].items():
    for target_currency, rate in currency_dict.items():
        record = {
            "date": date_str,
            "base_currency": base_currency,
            "target_currency": target_currency,
            "rate": rate,
        }
        flat_records.append(record)
```

*(For single-date endpoints like `/v1/2024-01-10?base=INR&symbols=USD,EUR`, there is only one `"date"` key at the top level—`data["date"]`—and `data["rates"]` directly maps `target_currency -> rate`, e.g. `data["rates"]["USD"]`.)*

---

## Task 5: API Exploration Findings

1. **Does the API require an API key?**
   - **No.** `https://api.frankfurter.dev/v1` is completely free, open, and requires no API key or sign-up.
2. **Does it support historical exchange rates?**
   - **Yes.** Both single past dates (`/v1/2024-01-10?base=INR`) and date ranges (`/v1/2024-01-01..2024-12-31?base=INR`) are supported.
3. **Can we request multiple target currencies?**
   - **Yes.** Pass a comma-separated list in `symbols` (e.g., `symbols=USD,EUR,GBP,JPY,AUD,SGD`).
   - **Replacement discovery (`AED` -> `AUD`):** Live exploration confirmed that `AED` is **not** in Frankfurter's 30 supported ECB currencies (`GET /v1/currencies`), returning `404` alone and being silently dropped when combined with valid codes. Because of this limitation, `AED` was replaced with **`AUD` (Australian Dollar)**, and all six active target currencies (`USD`, `EUR`, `GBP`, `JPY`, `AUD`, `SGD`) are verified as supported. Furthermore, our pipeline's pre-flight `/currencies` check (`UnknownCurrencyError`) prevents any unsupported code from being silently skipped.
4. **How does the API represent unavailable dates such as weekends and holidays?**
   - In **time-series range** requests, weekends and ECB holidays are **omitted** from the `rates` dictionary (no `null` placeholders are returned). In addition, if the requested start date is a holiday (like `2024-01-01`), `start_date` rolls back to the prior working day (`2023-12-29`).
   - In **single-date** requests (such as Saturday `2024-01-06`), the API returns HTTP `200` with the most recent prior working day's `"date"` (`"2024-01-05"`).
   - This confirms why Milestone 1 designed a full calendar generator (`datetime`) with forward-filling and `is_filled = True` (plus `Unavailable` for leading missing dates with no prior rate).
5. **What happens when an invalid currency code is supplied?**
   - Supplying an unknown currency as `base=XYZ` or alone in `symbols=XYZ` returns **HTTP `404`** with JSON body `{"message":"not found"}`.
   - Supplying an unknown currency mixed with valid ones (`symbols=USD,XYZ`) returns **HTTP `200`** and silently omits `XYZ`.
   - Supplying an invalid date format (`2024-13-45`) returns **HTTP `422`** with `{"message":"invalid date"}`.
6. **What is the difference between `/latest` and a historical date endpoint?**
   - `/latest` always returns the most recent published ECB working-day rates available on the server (for example, `"2026-12-11"` when queried on `"2026-12-14"`).
   - A historical endpoint (`/YYYY-MM-DD` or `/YYYY-MM-DD..YYYY-MM-DD`) targets a fixed past date or range and returns reproducible historical data.
7. **How can we request an entire year's data?**
   - Use the date-range endpoint format `/v1/YYYY-01-01..YYYY-12-31?base=INR&symbols=...` (ending on today's date for the current year), which returns all working-day rates for that year in a single HTTP request.
8. **What information should we cache for later offline use?**
   - Cache the unmodified raw JSON payloads in `data/raw/` for:
     1. The supported currency catalog (`/v1/currencies`) so pre-validation works offline when `USE_CACHE=true`.
     2. Each yearly historical time-series JSON response (`2021` through the current year) so repeated runs, testing, and analysis work offline without hitting rate limits or network outages.
