# Dry-Run Trace Table: Daily Percentage Change & Movement Classification

## 1. Purpose

This document provides a step-by-step **dry-run trace table** for the currency movement classification business rule implemented in `src/transformers.py` (`calculate_percentage_change()`, `classify_movement()`, and `classify_daily_movements()`). It verifies the math, threshold boundaries, and special-case handling by hand so the logic is easy to trace and explain during a project viva.

---

## 2. Business Rule

For each target currency (`USD`, `EUR`, `GBP`, `JPY`, `AUD`, `SGD`), records are processed in ascending chronological order (`oldest -> newest`):

1. **Leading unavailable records** (`is_available = False`, `rate = None`, `is_filled = False`) have no prior rate to copy forward; they are classified as **`Unavailable`** with `pct_change = None` and do not update `previous_real_rate`.
2. **Forward-filled records** (`is_available = True`, `is_filled = True`) represent weekends or ECB holidays; they are classified as **`Filled`** with `pct_change = None` and **never** update `previous_real_rate`.
3. **First real observation** (`is_available = True`, `is_filled = False`, `previous_real_rate = None`) has no prior real trading day to compare against; it is classified as **`No History`** with `pct_change = None`, and sets `previous_real_rate` to its rate.
4. **Subsequent real observations** (`is_available = True`, `is_filled = False`, `previous_real_rate` exists) compute the percentage change against `previous_real_rate`, take the absolute value, and classify using these rules (with `TOLERANCE = 1e-9` around thresholds):

| Daily Absolute Percentage Change | Classification |
| :--- | :--- |
| `>= 1.0%` (`abs_change >= 1.0 - 1e-9`) | **`Big Move`** |
| `>= 0.5%` and `< 1.0%` (`abs_change >= 0.5 - 1e-9`) | **`Notable`** |
| `< 0.5%` | **`Stable`** |
| First real observation (no previous real rate) | **`No History`** |
| Forward-filled observation (`is_filled = True`) | **`Filled`** |
| Leading unavailable observation (`is_available = False`) | **`Unavailable`** |

> **Important:** Forward-filled and unavailable rows are **never** classified as `Big Move`, `Notable`, or `Stable`, and percentage changes always compare consecutive **real** trading-day observations rather than the previous calendar row.

---

## 3. Percentage Change Formula

For any real trading day that has a previous real trading-day rate:

```text
pct_change = ((current_rate - previous_real_rate) / previous_real_rate) * 100
abs_change = abs(pct_change)
```

- `pct_change` keeps its `+` or `-` sign so downstream reports show whether INR strengthened (`+`) or weakened (`-`).
- `abs_change` removes the sign so both large gains (`+1.0%`) and large drops (`-1.0%`) are classified by magnitude.

---

## 4. Dry-Run Trace Table

The table below traces **four worked real trading-day inputs** (including exact `0.5%` and `1.0%` boundary values) using realistic `INR`-based rates (`1 INR -> foreign currency`):

| Step | Currency | `previous_real_rate` | `current_rate` | `is_filled` | `is_available` | Formula & Calculation | `pct_change` | `abs_change` | Classification Decision |
| :---: | :--- | :---: | :---: | :---: | :---: | :--- | :---: | :---: | :--- |
| **1** | `USD` | `0.012000` | `0.012030` | `False` | `True` | `((0.012030 - 0.012000) / 0.012000) * 100 = (0.000030 / 0.012000) * 100` | **`+0.25%`** | `0.25%` | `0.25 < 0.5` -> **`Stable`** |
| **2** | `USD` | `0.012000` | `0.012060` | `False` | `True` | `((0.012060 - 0.012000) / 0.012000) * 100 = (0.000060 / 0.012000) * 100` | **`+0.50%`** | `0.50%` | `0.50 >= 0.5 - 1e-9` and `< 1.0 - 1e-9` -> **`Notable`** *(exact `0.5%` boundary)* |
| **3** | `JPY` | `1.6000` | `1.5840` | `False` | `True` | `((1.5840 - 1.6000) / 1.6000) * 100 = (-0.0160 / 1.6000) * 100` | **`-1.00%`** | `1.00%` | `1.00 >= 1.0 - 1e-9` -> **`Big Move`** *(exact `1.0%` boundary)* |
| **4** | `EUR` | `0.011000` | `0.011110` | `False` | `True` | `((0.011110 - 0.011000) / 0.011000) * 100 = (0.000110 / 0.011000) * 100` | **`+1.00%`** | `1.00%` | `1.00 >= 1.0 - 1e-9` -> **`Big Move`** *(exact `1.0%` boundary)* |

### Step-by-Step Trace Explanation

- **Step 1 (`USD`, `Stable`):** On a real trading day, the rate increases from `0.012000` to `0.012030`. The change is `+0.000030 / 0.012000 * 100 = +0.25%`. Because `0.25% < 0.5%`, it is classified as **`Stable`**, and `previous_real_rate` updates to `0.012030`.
- **Step 2 (`USD`, exact `0.5%` boundary -> `Notable`):** Comparing `0.012060` against `0.012000` gives `+0.000060 / 0.012000 * 100 = +0.50%`. Because `0.50%` meets the `>= 0.5%` threshold (within floating-point tolerance) and is below `1.0%`, it is classified as **`Notable`**.
- **Step 3 (`JPY`, exact `-1.0%` boundary -> `Big Move`):** The rate drops from `1.6000` to `1.5840`, giving `-0.0160 / 1.6000 * 100 = -1.00%`. Taking the absolute value gives `1.00%`, which meets `>= 1.0%`, so the classification is **`Big Move`**.
- **Step 4 (`EUR`, exact `+1.0%` boundary -> `Big Move`):** The rate rises from `0.011000` to `0.011110`, giving `+0.000110 / 0.011000 * 100 = +1.00%`, which meets `>= 1.0%` and is classified as **`Big Move`**.

---

## 5. Special Cases

The following chronological `EUR` example demonstrates the three non-standard cases (`Unavailable`, `No History`, and `Filled`), and confirms that `previous_real_rate` only updates on real observations:

| Date | Day | Currency | `rate` | `is_filled` | `is_available` | `previous_real_rate` Before | Calculation | `pct_change` | Classification | `previous_real_rate` After |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- | :---: | :--- | :---: |
| `2021-01-01` | Fri | `EUR` | `None` | `False` | `False` | `None` | Leading ECB holiday (no prior rate exists) | `None` | **`Unavailable`** | `None` |
| `2021-01-04` | Mon | `EUR` | `0.011137` | `False` | `True` | `None` | First real API observation (no prior rate) | `None` | **`No History`** | `0.011137` |
| `2021-01-08` | Fri | `EUR` | `0.011200` | `False` | `True` | `0.011137` | `((0.011200 - 0.011137) / 0.011137) * 100 = +0.57%` | `+0.57%` | **`Notable`** | `0.011200` |
| `2021-01-09` | Sat | `EUR` | `0.011200` | `True` | `True` | `0.011200` | Weekend forward-filled from `2021-01-08` (skipped) | `None` | **`Filled`** | `0.011200` *(unchanged)* |
| `2021-01-11` | Mon | `EUR` | `0.011312` | `False` | `True` | `0.011200` | `((0.011312 - 0.011200) / 0.011200) * 100 = +1.00%` | `+1.00%` | **`Big Move`** | `0.011312` |

### Why These Special Cases Matter
1. **`Unavailable` (`2021-01-01`):** No synthetic rate is invented when the range begins on a holiday; `rate` stays `None` and `is_filled` stays `False`.
2. **`No History` (`2021-01-04`):** The very first real observation cannot measure a daily change, so `pct_change` is `None` instead of `0%` (`Stable`).
3. **`Filled` (`2021-01-09`):** Forward-filled weekend rows keep `pct_change = None` and are labeled `Filled` so non-trading days do not inflate `Stable` counts.
4. **Monday Comparison (`2021-01-11`):** Monday compares directly against Friday (`0.011200`) because `previous_real_rate` is updated only when `is_available = True` and `is_filled = False`.

---

## 6. Boundary Value Explanation

1. **Inclusive Lower Bounds:**
   - `Notable` starts at **exactly `0.5%`** (`abs_change >= 0.5%`) and covers everything strictly below `1.0%`.
   - `Big Move` starts at **exactly `1.0%`** (`abs_change >= 1.0%`). Therefore, an exact `1.0%` move is classified as **`Big Move`**, not `Notable`.
2. **Symmetric Handling via `abs()`:**
   - Both `+1.0%` and `-1.0%` have `abs_change = 1.0%` and classify as `Big Move`.
   - Both `+0.5%` and `-0.5%` have `abs_change = 0.5%` and classify as `Notable`.
3. **Floating-Point Tolerance (`TOLERANCE = 1e-9`):**
   - Computers represent decimal fractions like `0.012060` in binary floating point. In Python, evaluating `((0.012060 - 0.012000) / 0.012000) * 100` produces `0.4999999999999941`, which is `5.9e-15` below `0.5`.
   - Without a tolerance, an exact mathematical `0.5%` move would wrongly fall into `Stable`.
   - Subtracting `TOLERANCE = 1e-9` (`abs_change >= threshold - 1e-9`) ensures exact boundary values classify accurately as `Notable` (`>= 0.5 - 1e-9`) and `Big Move` (`>= 1.0 - 1e-9`), while genuinely smaller changes (such as `0.4999%`) remain `Stable`.

---

## 7. Conclusion

This dry-run trace confirms that the classification rule in `src/transformers.py`:
- Computes daily percentage changes strictly between consecutive real trading-day observations.
- Classifies exact `0.5%` and `1.0%` boundaries reliably despite IEEE-754 floating-point rounding.
- Keeps `Unavailable`, `No History`, and `Filled` records cleanly separated from `Stable`, `Notable`, and `Big Move` market classifications.
