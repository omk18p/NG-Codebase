# Viva Preparation Guide: Currency Exchange Rate Tracker

This guide is written to help you **understand the complete project deeply and explain it naturally** during your 15-minute college viva—without memorizing code line by line. It focuses on **why** each stage exists, **how** the data changes from step to step, and **what** every financial calculation means.

---

## 1. The Big Picture: The Project as a Story

### What Problem Are We Solving?
Imagine an Indian export/import company that regularly pays overseas suppliers in six foreign currencies: **US Dollars (`USD`)**, **Euros (`EUR`)**, **British Pounds (`GBP`)**, **Japanese Yen (`JPY`)**, **Australian Dollars (`AUD`)**, and **Singapore Dollars (`SGD`)**.

Every day, the Indian Rupee (`INR`) moves up or down against these currencies. If the finance team only checks today's rate on Google, they cannot answer long-term questions like:
- *Has the Rupee become stronger or weaker over the last five years?*
- *Which supplier currency fluctuates most unpredictably?*
- *In each recent month, which day would have given us the most dollars for `₹1,00,000`?*

Our **Currency Exchange Rate Tracker** solves this by automating the entire workflow—from fetching five+ years of historical rates (`2021-01-01` to today) all the way to producing clean datasets and a management-ready financial report (`report.md`).

### Where Does Our Data Come From?
We pull official **European Central Bank (ECB)** reference exchange rates from the free, public **Frankfurter API** (`https://api.frankfurter.dev/v1`). Because ECB rates are public open data, no API key, sign-up, or payment is required.

However, raw API data has two real-world challenges:
1. **Markets close on weekends and ECB holidays**, so those dates are completely missing from the API response.
2. **The API sends nested JSON grouped by year and date**, which needs cleaning, validation, calendar completion, and math before a finance team can use it.

### The Complete Data Journey

```text
Frankfurter API → Raw JSON Cache → Clean Flat Records → Complete Daily Dataset → Mathematical Analysis → CSV / JSON Files → Final Report
```

```mermaid
flowchart LR
    API["1. Frankfurter API (Working-Day Rates)"] --> RAW["2. Raw Cache in data/raw/ (Unmodified Yearly JSON)"]
    RAW --> CLEAN["3. Clean Flat Records (Bad Rows Saved to rejected/)"]
    CLEAN --> FILL["4. Complete Daily Calendar (Weekends/Holidays Filled)"]
    FILL --> MATH["5. Daily % Change & Labels (Big Move, Notable, Stable)"]
    MATH --> OUT["6. Processed CSV & JSON (data/processed/)"]
    OUT --> REP["7. Six Financial Analyses (report.md)"]
```

### Walking Through the Story Using One Real Example
To see how the project works from start to finish, let us follow **the very first days of January 2021** in our actual dataset (`INR` against `USD`, `EUR`, and `AUD`):

1. **Reading the settings:** The program starts by reading `.env` to learn the base currency (`INR`), the six target currencies, the start date (`2021-01-01`), whether to reuse saved files (`USE_CACHE=true`), and a `10`-second safety timeout for web requests.
2. **Checking currency names first:** Before pulling years of history, we ask Frankfurter's `/currencies` endpoint for the list of supported currencies (`30` total). If someone accidentally typed an invalid code like `XYZ`, the program stops immediately instead of wasting historical API calls.
3. **Pulling data year by year:** We split `2021-01-01` through today (`2026-12-16`) into one chunk per calendar year (`2021`, `2022`, ..., `2026`). Each yearly response is saved unmodified in `data/raw/` so future runs can reuse it offline.
4. **Flattening and filtering:** In our `2021` raw JSON, Frankfurter actually included `2020-12-31` (`USD = 0.013686`) because `2021-01-01` was New Year's Day (an ECB holiday). We flatten the nested JSON into simple daily rows, drop `2020-12-31` because it falls before `2021-01-01`, and remove any duplicate dates where two yearly chunks overlap.
5. **Checking data quality:** Every row must have a valid date, our configured currencies, and a positive number for its rate. If a corrupt row ever appears (such as a negative rate or missing value), we quarantine it with a clear reason into `rejected_records.json` rather than crashing the good data.
6. **Completing the calendar:** In our range starting `2021-01-01`:
   - `2021-01-01` (Fri holiday), `2021-01-02` (Sat), and `2021-01-03` (Sun) have **no earlier rate inside our window** (`2020-12-31` was excluded). Instead of inventing fake rates, we keep their rate empty and mark them **`Unavailable`**.
   - Monday `2021-01-04` is the **first real trading day** (`USD = 0.013694`, `EUR = 0.011137`, `AUD = 0.017739`). Since there is no earlier real day to compare against, it is labeled **`No History`**.
   - Tuesday `2021-01-05` (`AUD = 0.017722`) dropped `-0.0958%` (less than `0.5%`), so it is **`Stable`**.
   - Wednesday `2021-01-06` (`AUD = 0.017543`) dropped `-1.0100%` (`1.0%` or more), so it is flagged as a **`Big Move`**.
   - Friday `2021-01-08` has real rates (`USD = 0.013641`, `EUR = 0.011136`). Saturday `2021-01-09` and Sunday `2021-01-10` are missing, so we carry Friday's real rates forward and label those two weekend rows **`Filled`**.
   - Monday `2021-01-11` brings new real rates (`USD = 0.013613`, `EUR = 0.011192`), which we compare back to **Friday's real rates** (skipping the filled weekend): `USD` moved `-0.2053%` (**`Stable`**) and `EUR` rose `+0.5029%` (**`Notable`**).
7. **Saving and reporting:** After adding the **inverse rate** (`1 / rate`), we save `13,056` clean daily rows (`2,176` calendar days × `6` currencies) into `exchange_rates.csv` and `exchange_rates.json`. Finally, the reporting stage answers all six finance questions in `report.md`.

---

## 2. Understanding the Frankfurter API Visually

When our program asks Frankfurter for `2021` exchange rates (`base=INR`, `symbols=USD,EUR,AUD`), the API sends back a nested JSON dictionary that looks like this:

```json
{
  "amount": 1.0,
  "base": "INR",
  "start_date": "2020-12-31",
  "end_date": "2021-12-31",
  "rates": {
    "2020-12-31": {
      "AUD": 0.017729,
      "EUR": 0.011153,
      "USD": 0.013686
    },
    "2021-01-04": {
      "AUD": 0.017739,
      "EUR": 0.011137,
      "USD": 0.013694
    }
  }
}
```

### What Every Piece Means
- **`base: "INR"`:** Every number in this response tells us what **`1` Indian Rupee** is worth in another currency.
- **Date key (`"2021-01-04"`):** The specific ECB working day on which those exchange rates were published.
- **Currency codes (`"AUD"`, `"EUR"`, `"USD"`):** Standard 3-letter ISO currency codes inside each date.
- **Rate (`0.013694`):** On `2021-01-04`, **`1 INR = 0.013694 USD`**.
- **`rates`:** A two-level dictionary mapping each date to an inner dictionary of `{currency: rate}` pairs.
- **Why does one API response contain multiple currencies?** Passing `symbols=USD,EUR,GBP,JPY,AUD,SGD` lets us download all six currencies for an entire year in **one single HTTP request** instead of making six separate requests per year.
- **Why do we flatten the response?** Nested JSON is great for compact network transfer, but terrible for sorting, filling missing dates, calculating daily changes, or saving to CSV rows. Flattening converts each `(date, currency)` pair into its own clean row.

### Before and After: Raw JSON vs. Clean Processed Rows

| Stage | How the Data Looks |
|---|---|
| **Before (Raw Nested JSON)** | `{"base": "INR", "rates": {"2021-01-04": {"EUR": 0.011137, "USD": 0.013694}}}` |
| **After Flattening** | Two separate rows:<br>1) `2021-01-04`, `INR → EUR`, `rate = 0.011137`<br>2) `2021-01-04`, `INR → USD`, `rate = 0.013694` |
| **After Enrichment & Loading** | `2021-01-04, INR, EUR, 0.011137, inverse=89.7908, is_filled=False, is_available=True, pct_change=None, No History`<br>`2021-01-04, INR, USD, 0.013694, inverse=73.0247, is_filled=False, is_available=True, pct_change=None, No History` |

---

## 3. The Mathematics Behind the Project

Every formula in this project uses straightforward arithmetic and basic statistics. Here is each calculation using real values from our dataset.

### A. Exchange Rate and Inverse Exchange Rate

$$\text{Inverse Rate} = \frac{1}{\text{Rate}}$$

1. **What are we calculating?** How many Indian Rupees are needed to buy **1 unit** of a foreign currency.
2. **Why?** The API gives foreign units per `1 INR` (which are tiny decimals like `0.013694`). Business users usually think in the reverse direction: *"How many Rupees does 1 Dollar cost?"*
3. **Meaning of values:** `Rate` = foreign currency per `1 INR`; `Inverse Rate` = `INR` per `1` foreign unit.
4. **Step-by-step example (`2021-01-04`, USD):**
   - API rate = `0.013694` USD per `1 INR`
   - $\text{Inverse Rate} = \frac{1}{0.013694} \approx 73.0247\text{ INR per 1 USD}$
5. **Interpretation:** On `2021-01-04`, `1 USD` cost about `₹73.02`. By `2026-12-15` (rate `0.010870`), `1 USD` cost `1 / 0.010870 ≈ ₹92.00`.

### B. INR Strengthening vs. Weakening
Because **`1 INR = Rate` units of foreign currency**:
- If the rate **increases**, `1 INR` buys **more** foreign currency → **INR Strengthened** (positive `%` change).
- If the rate **decreases**, `1 INR` buys **less** foreign currency → **INR Weakened** (negative `%` change).

For example, between `2021-01-04` and `2026-12-15`:
- Against **`JPY`**, `1 INR` grew from `1.4102` Yen to `1.7614` Yen → **INR Strengthened (`+24.90%`)**.
- Against **`USD`**, `1 INR` fell from `0.013694` Dollars to `0.010870` Dollars → **INR Weakened (`-20.62%`)**.

### C. Daily Percentage Change

$$\text{Percentage Change} = \frac{\text{Current Rate} - \text{Previous Real Rate}}{\text{Previous Real Rate}} \times 100$$

1. **What are we calculating?** The percentage rise or fall in exchange rate from the last real trading day to today.
2. **Why?** Raw differences (like `+0.000056` EUR vs `+0.0016` JPY) cannot be compared across currencies with totally different scales. Percentages put all six currencies on a common scale.
3. **Meaning of values:** `Current Rate` = today's real rate; `Previous Real Rate` = most recent earlier real (non-filled) rate; `× 100` converts a decimal ratio into a percentage.
4. **Step-by-step example (`EUR`, Monday `2021-01-11` vs. Friday `2021-01-08`):**
   - Friday `2021-01-08` real rate = `0.011136`
   - Weekend `2021-01-09` & `2021-01-10` = forward-filled (skipped for comparison)
   - Monday `2021-01-11` real rate = `0.011192`

$$\text{Percentage Change} = \frac{0.011192 - 0.011136}{0.011136} \times 100 = \frac{0.000056}{0.011136} \times 100 \approx +0.5029\%$$

5. **Interpretation:** On Monday `2021-01-11`, the Rupee strengthened by `+0.5029%` against the Euro compared to the previous trading day (Friday).

### D. Daily Movement Classification (`Big Move`, `Notable`, `Stable`)
To measure the **size** of a move regardless of whether `INR` went up (`+`) or down (`-`), we take the **absolute value** (`abs(pct_change)`):

| Category | Exact Rule | Real Example from Our Data | Meaning |
|---|---|---|---|
| **Big Move** | `abs(% change) >= 1.0%` | `2021-01-06` `AUD`: `-1.0100%` (`abs = 1.01%`) | Major daily market swing (`>= 1%`) |
| **Notable** | `0.5% <= abs(% change) < 1.0%` | `2021-01-11` `EUR`: `+0.5029%` | Moderate daily movement (`0.5%` to `< 1%`) |
| **Stable** | `abs(% change) < 0.5%` | `2021-01-11` `USD`: `-0.2053%` (`abs = 0.21%`) | Calm, routine daily movement |
| **No History** | First real trading day | `2021-01-04` (all 6 currencies) | No earlier real day to compare against |
| **Filled** | Weekend or holiday carry-forward | `2021-01-09` & `2021-01-10` | Synthetic rate; excluded from market stats |
| **Unavailable** | Leading date with no prior rate | `2021-01-01` to `2021-01-03` | No rate exists; excluded from all analyses |

*(Practical note: Because computers store decimal fractions with tiny rounding inaccuracies—for example, an exact `0.5%` move may compute as `0.49999999999999`—our classification allows a tiny `1e-9` tolerance at the `0.5%` and `1.0%` boundaries so exact boundary moves are never mislabeled.)*

### E. Forward Filling Missing Dates
1. **What are we doing?** Building every calendar day from `2021-01-01` to today and copying the last real rate onto weekends and holidays.
2. **Why?** Financial timelines should not have missing calendar gaps, and on a weekend, Friday's closing rate remains the active rate until Monday.
3. **Rule when no prior rate exists:** Dates at the very start before the first working day (`2021-01-01`–`2021-01-03`) keep `rate = None`, `is_filled = False`, `is_available = False`, and label `Unavailable`.

| Date | Day | Status | `rate` (`USD`) | `is_filled` | `is_available` | `pct_change` | `classification` |
|---|---|---|---:|---|---|---:|---|
| `2021-01-01` | Fri | Leading Holiday | `None` | `False` | `False` | `None` | `Unavailable` |
| `2021-01-02` | Sat | Leading Weekend | `None` | `False` | `False` | `None` | `Unavailable` |
| `2021-01-03` | Sun | Leading Weekend | `None` | `False` | `False` | `None` | `Unavailable` |
| `2021-01-04` | Mon | Real (First Day) | `0.013694` | `False` | `True` | `None` | `No History` |
| `2021-01-08` | Fri | Real | `0.013641` | `False` | `True` | `+0.0660%` | `Stable` |
| `2021-01-09` | Sat | Forward-Filled | `0.013641` | `True` | `True` | `None` | `Filled` |
| `2021-01-10` | Sun | Forward-Filled | `0.013641` | `True` | `True` | `None` | `Filled` |
| `2021-01-11` | Mon | Real (vs `2021-01-08`) | `0.013613` | `False` | `True` | `-0.2053%` | `Stable` |

### F. Standard Deviation and Volatility

$$s = \sqrt{\frac{\sum_{i=1}^{n}(x_i - \bar{x})^2}{n - 1}}$$

1. **What are we calculating?** How widely a currency's daily percentage changes swing around its average daily change (sample standard deviation).
2. **Why?** Two currencies could both have an average daily change near `0%`, yet one moves smoothly (`±0.1%`) while the other jumps wildly (`±1.5%`). Standard deviation measures that risk.
3. **Meaning of symbols:**
   - $x_i$: each real daily `%` change (excluding `Filled`, `Unavailable`, and `No History`).
   - $\bar{x}$: the average (mean) of those daily `%` changes.
   - $x_i - \bar{x}$: how far day $i$ deviated from the average.
   - $n$: number of valid daily `%` changes (must be at least `2` so $n - 1 > 0$).
   - **Why square deviations?** Positive and negative swings would cancel to zero if added raw; squaring makes every deviation positive and weights large shocks more heavily.
   - **Why take the square root?** Squaring gives "percent squared"; the square root brings the answer back into `%`.
4. **Step-by-step example:** Suppose 3 trading days had changes `+1.0%`, `-2.0%`, `+1.0%`:
   - Mean $\bar{x} = (1.0 - 2.0 + 1.0) / 3 = 0.0\%$
   - Deviations: $+1.0$, $-2.0$, $+1.0$
   - Squared deviations: $1.0 + 4.0 + 1.0 = 6.0$
   - Divide by $n - 1 = 2$: $6.0 / 2 = 3.0$
   - Square root: $\sqrt{3.0} \approx 1.7321\%$
5. **Interpretation:** Higher standard deviation = higher risk/volatility. In our report, **`JPY` (`0.6239%`)** is the most volatile currency against `INR`, while **`USD` (`0.2696%`)** is the calmest.

### G. `₹1,00,000` to USD Conversion

$$\text{USD Amount} = 100{,}000 \times \text{USD per 1 INR}$$

1. **What are we calculating?** How many US Dollars a company receives when converting `₹1,00,000` on each real trading day.
2. **Why?** Shows the real Rupee-to-Dollar financial impact of timing payments well vs. poorly within each month.
3. **Step-by-step example (December 2026 from `report.md`):**
   - **Best day (`2026-12-15`, rate = `0.010870`):** `100,000 × 0.010870 = $1,087.00`
   - **Worst day (`2026-12-02`, rate = `0.010754`):** `100,000 × 0.010754 = $1,075.40`
   - **Difference (savings):** `$1,087.00 - $1,075.40 = $11.60`
4. **Interpretation:** Picking the right day in December 2026 yielded `$11.60` more per `₹1,00,000` (and in March 2026, timing saved `$36.30` per `₹1,00,000`).

### H. Indirect `USD → JPY` Cross-Rate Calculation

$$\text{JPY per USD} = \frac{\text{JPY per INR}}{\text{USD per INR}}$$

1. **What are we calculating?** The implied `USD → JPY` exchange rate derived from our `INR`-based dataset, compared against a direct `USD → JPY` API quote on the **exact same date**.
2. **Why?** Acts as an independent accuracy check. Mathematically, $(\text{JPY}/\text{INR}) \div (\text{USD}/\text{INR}) = \text{JPY}/\text{USD}$ because `INR` cancels out.
3. **Step-by-step example (`2026-12-15` from `report.md`):**
   - Real `JPY per 1 INR` = `1.761400`
   - Real `USD per 1 INR` = `0.010870`
   - **Derived cross rate:** $\frac{1.761400}{0.010870} \approx 162.0423\text{ JPY per USD}$
   - **Direct API rate (`/latest?base=USD&symbols=JPY`):** `162.0400 JPY per USD`
   - **Absolute difference:** $|162.042318 - 162.0400| = 0.002318\text{ JPY}$
   - **Percentage difference:** $\frac{162.042318 - 162.0400}{162.0400} \times 100 \approx +0.0014\%$
4. **Interpretation:** A tiny `0.0014%` gap happens naturally from currency rounding at ECB and proves our `INR` dataset aligns cleanly with direct global quotes.

### I. Gap-Filling Percentages

$$\text{Filled Record \%} = \frac{\text{Filled Records}}{\text{Total Records}} \times 100, \qquad \text{Filled Date \%} = \frac{\text{Dates With Any Filled Row}}{\text{Total Calendar Dates}} \times 100$$

1. **What are we calculating?** What share of our dataset is real market data versus forward-filled weekends/holidays or `Unavailable` leading dates.
2. **Why?** Transparency—any finance team using the dataset must know ~30% of rows are weekend/holiday carry-forwards.
3. **Real numbers from `report.md` (`2021-01-01` to `2026-12-16`):**
   - **Total records:** `13,056` (`2,176` calendar days × `6` currencies)
   - **Real records:** `9,156` → `9,156 / 13,056 × 100 = 70.13%`
   - **Forward-filled records:** `3,882` → `3,882 / 13,056 × 100 = 29.73%`
   - **Unavailable leading records:** `18` (`3` days × `6` currencies) → `18 / 13,056 × 100 = 0.14%`
   - **Calendar dates with filled rows:** `647` out of `2,176` distinct dates → `647 / 2,176 × 100 = 29.73%`

---

## 4. Important Project Decisions (Why We Built It This Way)

- **Why `INR` is the base currency:** The scenario models an Indian business paying overseas suppliers, so measuring how much foreign currency `1 INR` buys makes strengthening/weakening and `₹1,00,000` conversions direct.
- **Why we track six target currencies:** `USD`, `EUR`, `GBP`, `JPY`, `AUD`, and `SGD` represent major global trading partners with distinct market behaviors (calm currencies like `USD`/`SGD` vs. more volatile ones like `JPY`/`AUD`).
- **Why `AED` was replaced by `AUD`:** During API exploration, we discovered Frankfurter uses European Central Bank data (30 currencies) and does not support `AED` (UAE Dirham)—querying `AED` alone returned `404` and querying it alongside other codes caused Frankfurter to omit `AED` silently. `AUD` is officially supported in `/currencies`.
- **Why we fetch data year-wise:** Splitting multi-year requests into calendar years avoids huge HTTP payloads and timeouts, lets finished years (`2021`–`2025`) stay cached forever, and stops cleanly on today's date in the current year.
- **Why we validate currencies before historical extraction:** Because Frankfurter silently skips unsupported codes when mixed with valid ones, checking `/currencies` up front stops immediately with `UnknownCurrencyError` instead of producing incomplete data.
- **Why we cache raw API responses:** Saving unmodified JSON in `data/raw/` lets us rerun transformations, reporting, and demos offline (`USE_CACHE=true`) in under half a second without risking API rate limits or network outages.
- **Why we use forward filling:** Non-trading weekends and holidays have no new market quote, so Friday's closing rate stays the active reference rate until Monday, ensuring continuous daily calendars.
- **Why leading missing dates remain `Unavailable`:** When the requested start date (`2021-01-01`) begins on a holiday/weekend before any real observation exists in the window, inventing or guessing a rate would fabricate financial data.
- **Why filled records are excluded from percentage-change calculations:** Copying Friday's rate onto Saturday produces a `0%` difference artificially. Counting weekends as `0%` would inflate `Stable` days and understate true market volatility.
- **Why we compare consecutive real observations:** Comparing Monday back to Friday's real rate (`previous_real_rate`) accurately measures the actual market change between trading days.
- **Why we use standard deviation for volatility:** Average `%` change only shows overall direction (drift); standard deviation measures the spread/unpredictability of daily swings—which is the true financial definition of volatility.
- **Why we compare direct and indirect `USD–JPY` rates:** Checking `JPY/INR ÷ USD/INR` against `/latest?base=USD&symbols=JPY` on the exact same date verifies that our multi-currency dataset agrees with independent market quotes.
- **Why we use Core Python instead of Pandas/NumPy:** Building everything with plain Python lists, dictionaries, sets, loops, and the standard library makes every calculation transparent, avoids heavy library abstractions, and lets us explain every step easily in a viva.

---

## 5. Architecture & Practical OOP Explained Simply

Think of the project as a well-organized factory where each file has one clear job:

```mermaid
flowchart TD
    MAIN["main.py (Starts the Run & Prints Summary)"] --> CFG["src/config.py (Reads .env Settings)"]
    MAIN --> PIPE["src/pipeline.py (Connects ETL Stages & Tracks Metrics)"]
    PIPE --> EXT["src/extractors.py (API + Cache + Retries)"]
    PIPE --> TR["src/transformers.py (Clean + Fill + Classify)"]
    PIPE --> LD["src/loaders.py (Safe CSV/JSON Writers)"]
    MAIN --> REP["src/report.py (6 Analyses -> report.md)"]
    EXC["src/exceptions.py (Custom Error Types)"] -.-> EXT
    EXC -.-> TR
    EXC -.-> LD
    MOD["src/models.py (ExchangeRate OOP Class)"] -.-> TESTS["tests/test_pipeline.py (18 Offline Assert Checks)"]
```

### Role of Each Project File
- **`main.py`:** The control switch. It sets up logging, reads configuration, creates the extractor/transformer/loader, runs the pipeline inside a `with` block, generates `report.md`, and prints run metrics.
- **`src/config.py`:** Reads `.env`, converts strings into clean Python types (`list`, `bool`, `date`, `int`), and validates required rules (`start_date <= today`).
- **`src/exceptions.py`:** Defines three clear custom errors—`UnknownCurrencyError`, `APIExtractionError`, and `DataValidationError`—so logs immediately show *where* and *why* something failed.
- **`src/models.py`:** Contains the `ExchangeRate` domain class representing one validated rate observation (with rate protection, inverse calculation, equality, and percentage change).
- **`src/extractors.py`:** Handles `/currencies` validation, yearly window splitting, local caching in `data/raw/`, `10s` timeouts, `2s/4s/8s` retries, and HTTP `429` `Retry-After` waiting.
- **`src/transformers.py`:** Flattens nested JSON, quarantines bad records with reasons, filters out-of-range dates, removes duplicates, builds full calendars with forward filling, and classifies daily movements.
- **`src/loaders.py`:** Computes `inverse_rate`, prevents duplicates on reruns, and writes CSV, JSON, and `rejected_records.json` safely using temporary files (`os.replace`) so outputs are never half-written.
- **`src/pipeline.py`:** Defines the OOP pipeline blueprint—abstract base classes (`BaseExtractor`, `BaseTransformer`, `BaseLoader`), concrete adapters, `ChainedTransformer`, and `DataPipeline` with metrics and context-manager support.
- **`src/report.py`:** Runs the six business analyses (including optional cached `USD → JPY` lookup) and formats `report.md`.
- **`tests/test_pipeline.py`:** Runs 18 plain-`assert` automated checks completely offline using fake HTTP responses (`FakeResponse`) and temporary directories.
- **`explore.py`:** Standalone warm-up script from Milestone 2 showing basic HTTP `GET` and `POST` requests (not part of the main pipeline run).
- **`design/`:** Early planning documents (`decomposition.md`, `pseudocode.md`, `flowchart.md`, `dry_run.md`, `api_exploration.md`) created before writing production code.

### Practical OOP Concepts in Our Project
- **Class and Object:** A class is a blueprint; an object is one real item built from it. *Project example:* `ExchangeRate` is the blueprint for a currency quote, and `ExchangeRate("2024-01-10", "USD", 0.0125)` is one specific quote object.
- **Encapsulation:** Hiding internal data and validating changes through controlled accessors. *Project example:* `ExchangeRate.rate` uses a `@property` setter so setting `fx.rate = 0` or `-1` is blocked with `ValueError`, and `DataPipeline` hides metrics in `self.__metrics` so callers read a safe copy via `get_metrics()`.
- **Inheritance:** Creating a specialized class that builds on a parent class. *Project example:* `UnknownCurrencyError`, `APIExtractionError`, and `DataValidationError` inherit from `Exception`, while `FrankfurterExtractor` inherits from `BaseExtractor`.
- **Abstract Classes:** Parent blueprints (`abc.ABC`) that declare *what* methods a component must have (`extract()`, `transform()`, `load()`) without allowing anyone to instantiate the incomplete base class directly. *Project example:* `BaseExtractor`, `BaseTransformer`, and `BaseLoader`.
- **Dependency Injection:** Passing components into a class from outside instead of hardcoding them inside. *Project example:* `DataPipeline(extractor, transformer, loader)` accepts any valid extractor, transformer, or loader—so `main.py` passes `FrankfurterExtractor`, while tests pass `FakeExtractor`.
- **Context Manager:** An object used with Python's `with` statement that manages setup and guaranteed cleanup/exit logging. *Project example:* `with DataPipeline(...) as pipeline:` logs entry and clean or failed exit via `__enter__` and `__exit__`.

---

## 6. Explaining the Six Final Analyses

All six answers in `report.md` come from our `2021-01-01` to `2026-12-16` dataset (`13,056` rows):

### 1. INR Strengthening and Weakening Ranking
- **Question:** By what percent did `INR` move against each currency since `2021-01-01`, ranked strongest to weakest?
- **Why useful:** Shows long-term gain or loss in purchasing power per supplier currency.
- **Data & Math:** Compares first and last **real** rates per currency using `(end - start) / start × 100`, ranked high to low.
- **Real Result (`report.md`):** `1. JPY (+24.90%, Strengthened)`, `2. AUD (-4.88%)`, `3. EUR (-9.06%)`, `4. GBP (-15.59%)`, `5. USD (-20.62%)`, `6. SGD (-21.61%, Weakened)`.
- **What it tells us:** Since `2021-01-04`, the Rupee gained strongly against the Japanese Yen (`+24.90%`) but weakened against the other five currencies.

### 2. Most Volatile Currency
- **Question:** Which currency had the widest daily percentage swings?
- **Why useful:** Identifies which currency poses the highest short-term budget risk.
- **Data & Math:** Sample standard deviation (`statistics.stdev`) across valid real daily `%` changes (`>= 2` observations required).
- **Real Result (`report.md`):** Across `1,525` observations each, **`JPY` (`0.6239%`)** is #1 most volatile, followed by `AUD` (`0.6085%`), `GBP` (`0.4833%`), `EUR` (`0.4433%`), `SGD` (`0.2965%`), and `USD` (`0.2696%`).
- **What it tells us:** `JPY` fluctuates more than twice as much day-to-day as `USD`.

### 3. Big Move Days Per Currency, Per Year
- **Question:** How many `>= 1.0%` daily moves occurred per currency in each year (`2021`–`2026`)?
- **Why useful:** Pinpoints which specific years experienced sudden currency shocks.
- **Data & Math:** Counts real observations labeled `Big Move`, grouped by currency and year.
- **Real Result (`report.md`):** Totals: `AUD = 142` (`47` in `2022`), `JPY = 138` (`33` in `2022`), `GBP = 72`, `EUR = 61`, `USD = 10`, `SGD = 9`.
- **What it tells us:** `2022` was unusually turbulent across `AUD`, `JPY`, and `GBP`, whereas `USD` and `SGD` rarely moved `1%` in a single day.

### 4. Best & Worst `₹1,00,000` to USD Conversion Days (Last 12 Months)
- **Question:** For each of the last 12 months, which day gave the most USD for `₹1,00,000`, which gave the least, and what was the dollar spread?
- **Why useful:** Measures real financial savings from timing overseas USD payments.
- **Data & Math:** `100,000 × rate` on real `USD` days per month; picks max and min.
- **Real Result (`report.md`):** In `2026-03`, converting on `2026-03-05` yielded `$1,091.10` vs. `$1,054.80` on `2026-03-27` (a `$36.30` difference per lakh). In `2026-12`, `2026-12-15` (`$1,087.00`) beat `2026-12-02` (`$1,075.40`) by `$11.60`.
- **What it tells us:** Choosing the right conversion date within a single month makes a measurable dollar difference.

### 5. Indirect `USD → JPY` Cross-Rate vs. Direct API Rate
- **Question:** How closely does our derived `USD → JPY` rate match Frankfurter's direct quote on the same day?
- **Why useful:** Verifies internal consistency across our `INR`-based rates.
- **Data & Math:** `JPY per INR ÷ USD per INR` on the exact date from `/latest?base=USD&symbols=JPY`.
- **Real Result (`report.md`, `2026-12-15`):** Derived `162.0423` vs. Direct `162.0400` (`0.002318 JPY` / `+0.0014%` difference).
- **What it tells us:** Our dataset is mathematically consistent with direct global exchange quotes.

### 6. Gap-Filling and Data-Quality Summary
- **Question:** How many rows and dates were forward-filled vs. real or unavailable?
- **Why useful:** Prevents stakeholders from mistaking synthetic weekend rows for real market trading days.
- **Data & Math:** Percentages over `13,056` total rows and `2,176` distinct dates.
- **Real Result (`report.md`):** `9,156` real (`70.13%`), `3,882` filled (`29.73%`), `18` unavailable (`0.14%`), and `647` of `2,176` calendar dates (`29.73%`) contain filled rows.

---

## 7. Viva Preparation Kit

### A. 2-Minute Spoken Introduction

> "My project is a **Currency Exchange Rate Tracker** built in Core Python with `requests` and `python-dotenv`, intentionally without NumPy or Pandas. It solves a real finance problem for an Indian business paying foreign suppliers in six currencies—USD, EUR, GBP, JPY, AUD, and SGD—by collecting daily rates from `2021-01-01` to today and turning them into actionable insights.
>
> First, the pipeline loads settings from `.env` and checks Frankfurter's `/currencies` endpoint up front so any invalid currency fails immediately before historical calls. Then it fetches rates one calendar year at a time, caches raw JSON in `data/raw/` so repeated runs work offline, and handles timeouts, retries (`2s`, `4s`, `8s`), and HTTP `429` rate limits cleanly.
>
> Next, the transformation stage flattens the nested JSON into daily records, quarantines any invalid rows with reasons into `rejected_records.json`, removes out-of-range dates like `2020-12-31`, builds a complete calendar by forward-filling weekends and holidays, keeps leading unknown dates as `Unavailable`, and classifies daily moves as `Big Move`, `Notable`, or `Stable` strictly between consecutive real trading days.
>
> Finally, the loader writes duplicate-free CSV and JSON files safely via temporary files, and the reporting module generates `report.md` answering six business questions—covering `INR` performance, currency volatility, Big Move counts, optimal `₹1,00,000` conversion timing, a `USD–JPY` cross-rate check, and gap-filling quality."

---

### B. 15-Minute Viva Explanation Sequence

| Time | Focus Area | What to Highlight |
|---|---|---|
| **0:00 – 2:00** | Problem & Goal | Export company scenario, `INR` base, 6 currencies (`AUD` replacing unsupported `AED`), outputs |
| **2:00 – 4:30** | API & Extraction | Frankfurter endpoints, `/currencies` pre-check, yearly chunking, caching, `429` & `2/4/8s` retries |
| **4:30 – 8:00** | Cleaning & Math | Flattening, quarantine, `2021-01-01`–`2021-01-11` story (`Unavailable` vs `Filled` vs `Real`), `%` change, `0.5%`/`1.0%` rules |
| **8:00 – 10:30** | OOP & Safe Storage | `ExchangeRate`, `ABC` bases, adapters, dependency injection, `__metrics`, context manager, atomic writes |
| **10:30 – 13:00** | Six Analyses (`report.md`) | Walk through the real numbers (`JPY +24.90%`, `JPY` most volatile, `2022` spikes, `162.0423` vs `162.0400`) |
| **13:00 – 15:00** | Testing & Q&A | 18 plain-`assert` offline tests (`FakeResponse`, temp directories) and live questions |

---

### C. 22 Important Viva Questions & Short Spoken Answers

1. **Why do we track `INR` as the base currency?**
   Because an Indian company spends Rupees to buy foreign currencies; `base=INR` lets us directly see how much foreign currency `1 INR` buys.
2. **Why did you replace `AED` with `AUD`?**
   Live API exploration proved ECB/Frankfurter does not support `AED` (it returns `404` alone or gets silently dropped alongside valid codes), whereas `AUD` is officially supported.
3. **Why not use Pandas or NumPy?**
   Building the pipeline in Core Python keeps every transformation transparent, avoids extra heavy dependencies, and directly demonstrates core Python data structures and standard-library skills.
4. **Why validate currencies against `/currencies` before fetching historical data?**
   Because Frankfurter silently ignores an invalid currency when valid currencies are also requested; pre-checking guarantees we raise `UnknownCurrencyError` early instead of getting incomplete results.
5. **Why fetch historical data year by year instead of all 5 years at once?**
   Smaller yearly requests avoid timeouts, cache completed years (`2021`–`2025`) permanently, and keep the API polite.
6. **How does caching work when `USE_CACHE=true`?**
   Before calling the API, the extractor checks `data/raw/`; if valid JSON cache files exist, it loads them directly with zero network calls.
7. **Why did `2020-12-31` show up inside your `2021` raw cache file?**
   Because `2021-01-01` was an ECB holiday, so Frankfurter returned the last prior working day (`2020-12-31`). Our date filter cleanly removes dates before `2021-01-01`.
8. **Why flatten the nested API JSON?**
   Nested `{date: {currency: rate}}` dictionaries are hard to sort, gap-fill, or save as CSV rows. Flattening gives one uniform record per `(date, currency)`.
9. **What happens if an invalid record appears in the input?**
   Instead of crashing valid rows, it is quarantined into `data/rejected/rejected_records.json` along with a `"reason"` explaining what failed.
10. **What happens if every single record fails validation?**
    The pipeline saves `rejected_records.json` for debugging, avoids writing empty CSV/JSON files, marks `status="failed"`, and raises `DataValidationError`.
11. **Why do we forward fill weekends and holidays, and why are `2021-01-01`–`03` not filled?**
    Weekends carry Friday's closing rate because markets are closed, whereas `2021-01-01`–`03` have no prior real rate inside our date window—inventing a rate would fabricate data, so they stay `Unavailable`.
12. **Why are `Filled` rows excluded from `%` change and `Stable` counts?**
    A filled row is just a copy of Friday's price (`0%` change). Classifying it as `Stable` would artificially inflate calm-day counts and distort volatility.
13. **How is Monday's `%` change calculated after a filled weekend?**
    It compares Monday's real rate against Friday's real rate (`previous_real_rate`), because `previous_real_rate` is only updated on real trading days.
14. **Why take `abs(pct_change)` when classifying `Big Move`, `Notable`, and `Stable`?**
    A `-1.2%` drop and a `+1.2%` jump are both 1.2% shocks in size; `abs()` classifies magnitude while `pct_change` keeps the sign to show direction.
15. **What does a higher `rate` mean vs. a higher `inverse_rate`?**
    Higher `rate` means `1 INR` buys more foreign currency (INR strengthened). Higher `inverse_rate` means `1` foreign unit costs more Rupees (INR weakened).
16. **Why use sample standard deviation (`n - 1`) for volatility instead of average `%` change?**
    The average only shows net direction (positive and negative swings cancel out); standard deviation measures how widely daily returns fluctuate around that average.
17. **Why do we compare the derived `USD → JPY` rate against `/latest?base=USD&symbols=JPY`?**
    To cross-verify our `INR`-based calculations against an independent direct API quote on the exact same date (`162.0423` vs `162.0400`, only `0.0014%` rounding variance).
18. **How do you prevent duplicate rows if you run `main.py` twice?**
    The loader deduplicates records by `(date, base_currency, target_currency)` before writing, raising `DataValidationError` if two rows conflict and ignoring identical duplicates.
19. **What is atomic file writing and why use it?**
    Writing to a temporary `.tmp_*.part` file first and swapping via `os.replace()` ensures existing CSV/JSON files are never left half-written if a write fails.
20. **What is dependency injection in `DataPipeline`?**
    `DataPipeline` receives its extractor, transformer, and loader from outside rather than creating them internally, letting us swap in fake components during offline testing.
21. **Why keep metrics private in `__metrics`?**
    It prevents external code from altering counts accidentally; callers read a safe copy through `get_metrics()`.
22. **How do your 18 tests run without calling the real API?**
    By passing a fake request function returning `FakeResponse` objects, using temporary folders (`tempfile`) for files, and skipping real wait delays during retry checks.

---

### D. 7 Challenging Follow-Up Questions

1. **"If `USE_CACHE=true`, why did `main.py` fetch from the API again when you ran it on a new day?"**
   Because `end_date` automatically defaults to `date.today()`. Past years (`2021`–`2025`) still load from cache, while the current year's cache filename includes `end_date` (`rates_INR_2026-01-01_<today>.json`), so a new calendar day fetches fresh data for the current year only.
2. **"Why didn't you compute `ExchangeRate` objects inside the main transformer for all 13,056 rows?"**
   `ExchangeRate` encapsulates single-observation validation and OOP methods cleanly in `models.py`, while batch processing uses plain dictionaries so pipeline-specific fields (`is_filled`, `is_available`, `pct_change`, `classification`, `inverse_rate`) map directly to CSV and JSON.
3. **"Why is `1e-9` tolerance used around `0.5%` and `1.0%` thresholds?"**
   Binary floating-point arithmetic can evaluate an exact `0.5%` move as `0.49999999999999`, which would wrongly classify as `Stable` without a tiny rounding tolerance.
4. **"Why do you check `len >= 2` before computing `statistics.stdev()`?"**
   Sample standard deviation divides by `n - 1`. With `0` or `1` observation, `n - 1 <= 0`, which causes division by zero (`StatisticsError`).
5. **"Why did you catch `DataValidationError` instead of `Exception` when quarantining bad rows?"**
   Catching generic `Exception` would hide real programming bugs as "bad input data." Catching only `DataValidationError` quarantines bad data while letting bugs fail loudly.
6. **"Why does `analyze_usd_jpy_cross_rate()` require an exact date match instead of using the nearest earlier date?"**
   Comparing rates from two different dates would mix different market conditions and create fake discrepancies, so it reports `no_matching_date` if that exact real date is missing.
7. **"What is the difference between `3,882 / 13,056` and `647 / 2,176` in Analysis 6?"**
   `3,882 / 13,056` is the **record-level** share of all currency-day rows that were filled; `647 / 2,176` is the **date-level** share of distinct calendar days that needed at least one filled row.

---

### E. Important Concepts You Must Not Confuse

| Term A | Term B | Clear Difference |
|---|---|---|
| **`rate`** (`0.01087 USD`) | **`inverse_rate`** (`92.00 INR`) | `rate` = foreign currency per `1 INR`. `inverse_rate` (`1 / rate`) = `INR` per `1` foreign unit. |
| **Real** | **Filled** | Real comes from ECB API (`is_filled=False`). Filled is copied from the prior real day on holidays/weekends (`is_filled=True`, `pct_change=None`). |
| **`is_filled`** | **`is_available`** | `is_available` is `True` whenever a numeric rate exists (Real or Filled). `is_filled` is `True` *only* on carried-forward gap rows. |
| **`No History`** | **`Unavailable`** | `No History` = first **real** trading day (has a rate, no prior day for `%` change). `Unavailable` = leading gap day with **no** rate at all (`rate=None`). |
| **Previous calendar day** | **Previous real day** | Monday's `%` change compares to **Friday's real rate**, never updating `previous_real_rate` on filled weekend rows. |
| **INR Strengthened** | **INR Weakened** | Since `INR` is base: **higher** rate (`+%`) = INR **Strengthened**; **lower** rate (`-%`) = INR **Weakened**. |
| **Standard deviation** | **Average (`mean`)** | Mean shows typical daily direction; standard deviation shows how widely daily changes swing (risk/volatility). |
| **Direct rate** | **Cross rate** | Direct comes straight from `/latest?base=USD&symbols=JPY` (`162.0400`). Cross rate derives `USD → JPY` from `INR` data (`1.761400 / 0.010870 = 162.0423`). |
| **Record `%`** | **Date `%`** | Record `%` divides filled rows by `13,056` total rows; Date `%` divides days with filled rows by `2,176` total calendar days. |
| **Retryable errors** | **Non-retryable errors** | Network issues, `429`, and `5xx` retry (`2/4/8s` or `Retry-After`). Bad client requests (`404`, `422`) fail immediately. |
