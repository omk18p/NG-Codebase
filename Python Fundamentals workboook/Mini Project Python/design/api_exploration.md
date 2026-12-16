# API Exploration Notes

## 1. API Chosen and Why
We use the **Frankfurter API** (`https://api.frankfurter.dev/v1`), which publishes official European Central Bank (ECB) reference exchange rates.
- **Free and open:** No API key, account, or billing is required.
- **Simple JSON format:** Easy to parse into Python dictionaries using `requests` without extra parsing libraries.
- **Read-only:** Our main tracker only sends `GET` requests (while `explore.py` also demonstrates a sample `POST` request to `https://jsonplaceholder.typicode.com/posts`).

**Project configuration:** `BASE_CURRENCY=INR`, `TARGETS=USD,EUR,GBP,JPY,AUD,SGD`, `START_DATE=2021-01-01` to today.

---

## 2. Important Endpoints Used

1. **Supported Currencies:** `GET /v1/currencies`
   - Returns all 30 currency codes and full names supported by Frankfurter.
   - Used first (or loaded from `data/raw/currencies.json`) to verify `BASE_CURRENCY` and all `TARGETS` before fetching historical data.
2. **Historical Time Series:** `GET /v1/{start_date}..{end_date}` with `params={"base": "INR", "symbols": "USD,EUR,GBP,JPY,AUD,SGD"}`
   - Fetches one calendar year at a time using `year_windows()`.
3. **Direct Cross Rate:** `GET /v1/latest` with `params={"base": "USD", "symbols": "JPY"}`
   - Used in Analysis 5 (`src/report.py`) to compare the direct `USD -> JPY` rate against our `INR`-derived cross rate on the same date.

---

## 3. Sample Request and Response Structure

Request for 2021:
`GET https://api.frankfurter.dev/v1/2021-01-01..2021-12-31?base=INR&symbols=USD,EUR,GBP,JPY,AUD,SGD`

Sample response excerpt (from `data/raw/rates_INR_2021-01-01_2021-12-31.json`):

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

**How it is structured:**
- Top-level dictionary holds metadata (`amount`, `base`, `start_date`, `end_date`) and `rates`.
- `rates` is a nested dictionary: `date_string -> {currency_code: rate}`.
- Each rate represents how many units of that foreign currency equal `1 INR` on that working day.

---

## 4. Key Observations and Limitations

1. **`AED` replaced by `AUD`:** The original problem statement listed `AED` (UAE Dirham), but live testing against `/v1/currencies` showed `AED` is not in Frankfurter's 30 ECB currencies (querying `AED` alone returns HTTP `404`). We replaced `AED` with `AUD` (Australian Dollar).
2. **Silent omission of invalid codes:** If an invalid code like `XYZ` is passed alongside valid codes (`symbols=USD,XYZ`), Frankfurter returns HTTP `200` and silently drops `XYZ`. Pre-validating against `/currencies` and raising `UnknownCurrencyError` prevents this.
3. **Weekends and holidays are omitted:** Non-trading days (such as `2021-01-01`, `2021-01-02`, `2021-01-03`) are not returned as `null`; they are simply absent from `rates`.
4. **Holiday boundary rollback:** Because `2021-01-01` is an ECB holiday, asking for `2021-01-01..2021-12-31` returns `"start_date": "2020-12-31"` and includes `2020-12-31` in `rates`. Our transformer filters out dates before `START_DATE` and deduplicates any overlap between yearly chunks.
5. **Caching:** Raw responses are saved untouched in `data/raw/` so repeated runs with `USE_CACHE=true` avoid unnecessary network calls.
