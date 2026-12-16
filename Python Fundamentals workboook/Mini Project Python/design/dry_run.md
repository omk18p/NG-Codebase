# End-to-End Dry Run Trace

This trace follows a small 6-day slice (`2021-01-01` to `2021-01-06`, base `INR`, targets `AUD` and `USD`) using actual project rates to show how data changes at every stage.

---

## 1. Raw API Input (Simulated 2021 Chunk)

```json
{
  "base": "INR",
  "rates": {
    "2020-12-31": {"AUD": 0.017729, "USD": 0.013686},
    "2021-01-04": {"AUD": 0.017739, "USD": 0.013694, "XYZ": -0.5},
    "2021-01-05": {"AUD": 0.017722, "USD": 0.013654},
    "2021-01-06": {"AUD": 0.017543, "USD": 0.013678}
  }
}
```

---

## 2. Flattening, Validation & Filtering

1. **Flatten:** Nested JSON becomes `10` flat rows `(date, base_currency, target_currency, rate)`.
2. **Validate & Quarantine:**
   - The `2021-01-04` row `{"target_currency": "XYZ", "rate": -0.5}` fails target-currency and positive-rate checks and goes to `rejected_records.json` with a `reason`.
   - The remaining `9` valid rows continue.
3. **Date Filter (`2021-01-01` to `2021-01-06`):**
   - `2020-12-31` (`AUD` and `USD`) is dropped because it falls before `start_date`, leaving `6` valid in-range rows.

---

## 3. Calendar Generation, Forward Filling & Classification

Showing the `AUD` timeline (`start_date = 2021-01-01` to `2021-01-06`):

| Date | Day | Observed Rate | `is_filled` | `is_available` | `previous_real_rate` Used | Calculation & `pct_change` | Classification |
|---|---|---:|---|---|---:|---|---|
| `2021-01-01` | Fri | `None` | `False` | `False` | `None` | Leading holiday, no prior rate (`None`) | **Unavailable** |
| `2021-01-02` | Sat | `None` | `False` | `False` | `None` | Leading weekend, no prior rate (`None`) | **Unavailable** |
| `2021-01-03` | Sun | `None` | `False` | `False` | `None` | Leading weekend, no prior rate (`None`) | **Unavailable** |
| `2021-01-04` | Mon | `0.017739` | `False` | `True` | `None` | First real observation (`None`) | **No History** |
| `2021-01-05` | Tue | `0.017722` | `False` | `True` | `0.017739` | `((0.017722 - 0.017739) / 0.017739) * 100 = -0.0958%` | **Stable** (`< 0.5%`) |
| `2021-01-06` | Wed | `0.017543` | `False` | `True` | `0.017722` | `((0.017543 - 0.017722) / 0.017722) * 100 = -1.0100%` | **Big Move** (`>= 1.0%`) |

*(Weekend & Notable examples from the following week in our dataset: on `2021-01-09` and `2021-01-10`, `EUR` carries forward `0.011136` with `is_filled=True`, `pct_change=None`, and `classification="Filled"`; on Monday `2021-01-11`, `EUR = 0.011192` compares against Friday `0.011136`, giving `+0.5029%` → **Notable** because `0.5% <= 0.5029% < 1.0%`.)*

**Boundary rule note:** We classify using `abs(pct_change) >= threshold - 1e-9` so floating-point rounding (like `0.49999999999999` for an exact `0.5%` move) still lands in `Notable` or `Big Move`.

---

## 4. Final Output (`exchange_rates.csv` / `exchange_rates.json`)

The loader adds `inverse_rate = 1 / rate` (`None` when `rate` is `None`), sorts by `(date, target_currency)`, and writes:
- **Processed (`12` rows = `6` days × `2` currencies):** e.g., `2021-01-06, INR, AUD, 0.017543, 57.0028, False, True, -1.010044, Big Move`.
- **Rejected (`1` row):** `2021-01-04, XYZ, -0.5` saved separately in `data/rejected/rejected_records.json` with its rejection reason.
