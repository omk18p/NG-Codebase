# Currency Exchange Rate Tracker — Financial Analysis Report

- **Base Currency:** `INR`
- **Target Currencies:** `USD, EUR, GBP, JPY, AUD, SGD`
- **Requested Date Range:** `2021-01-01` to `2026-12-14`
- **Generated At:** `2026-12-14 14:34:24`

---

## 1. INR Strengthening and Weakening Since 2021-01-01

Calculated using the first and last available **real** trading-day observations per currency (excluding forward-filled and unavailable rows). Positive percentage change indicates INR strengthened.

| Rank | Currency | First Real Date | Start Rate | Last Real Date | End Rate | % Change | INR Movement |
| :---: | :--- | :--- | :---: | :--- | :---: | :---: | :--- |
| 1 | JPY | 2021-01-04 | 1.410200 | 2026-12-11 | 1.744200 | +23.68% | Strengthened |
| 2 | AUD | 2021-01-04 | 0.017739 | 2026-12-11 | 0.016561 | -6.64% | Weakened |
| 3 | EUR | 2021-01-04 | 0.011137 | 2026-12-11 | 0.010000 | -10.21% | Weakened |
| 4 | GBP | 2021-01-04 | 0.010041 | 2026-12-11 | 0.008351 | -16.84% | Weakened |
| 5 | USD | 2021-01-04 | 0.013694 | 2026-12-11 | 0.010820 | -20.99% | Weakened |
| 6 | SGD | 2021-01-04 | 0.018040 | 2026-12-11 | 0.014024 | -22.26% | Weakened |

---

## 2. Most Volatile Currency

- **Statistical Method:** sample standard deviation (statistics.stdev, n - 1 denominator)
- **Most Volatile Currency:** **JPY**

| Currency | Valid % Change Observations | Std Dev (Daily %) | Status |
| :--- | :---: | :---: | :--- |
| AUD | 1523 | 0.6080% | ok |
| EUR | 1523 | 0.4429% | ok |
| GBP | 1523 | 0.4828% | ok |
| JPY | 1523 | 0.6240% | ok |
| SGD | 1523 | 0.2963% | ok |
| USD | 1523 | 0.2696% | ok |

---

## 3. Big Move Days Per Currency, Per Year

| Currency | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 | Total |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| AUD | 11 | 47 | 37 | 12 | 14 | 20 | 141 |
| EUR | 4 | 18 | 11 | 7 | 12 | 9 | 61 |
| GBP | 4 | 28 | 10 | 5 | 15 | 10 | 72 |
| JPY | 7 | 33 | 31 | 27 | 29 | 11 | 138 |
| SGD | 2 | 0 | 0 | 2 | 4 | 1 | 9 |
| USD | 4 | 4 | 0 | 0 | 1 | 1 | 10 |

---

## 4. Best & Worst Days to Convert ₹1,00,000 to USD (Last 12 Months)

Window: `2026-01-01` to `2026-12-14` using real USD observations (`100,000 INR * INR_to_USD_rate`).

| Month | Best Date | Best USD | Worst Date | Worst USD | Difference (USD) |
| :--- | :--- | :---: | :--- | :---: | :---: |
| 2026-01 | 2026-01-07 | $1,113.00 | 2026-01-28 | $1,087.70 | $25.30 |
| 2026-02 | 2026-02-03 | $1,109.40 | 2026-02-02 | $1,092.00 | $17.40 |
| 2026-03 | 2026-03-05 | $1,091.10 | 2026-03-27 | $1,054.80 | $36.30 |
| 2026-04 | 2026-04-08 | $1,084.40 | 2026-04-30 | $1,053.60 | $30.80 |
| 2026-05 | 2026-05-07 | $1,060.90 | 2026-05-20 | $1,032.80 | $28.10 |
| 2026-06 | 2026-06-19 | $1,060.10 | 2026-06-04 | $1,044.00 | $16.10 |
| 2026-07 | 2026-07-07 | $1,053.00 | 2026-07-23 | $1,035.40 | $17.60 |
| 2026-08 | 2026-08-05 | $1,051.30 | 2026-08-19 | $1,044.30 | $7.00 |
| 2026-09 | 2026-09-03 | $1,058.30 | 2026-09-28 | $1,041.80 | $16.50 |
| 2026-10 | 2026-10-21 | $1,058.50 | 2026-10-08 | $1,033.30 | $25.20 |
| 2026-11 | 2026-11-25 | $1,084.20 | 2026-11-02 | $1,053.60 | $30.60 |
| 2026-12 | 2026-12-11 | $1,082.00 | 2026-12-02 | $1,075.40 | $6.60 |

---

## 5. USD to JPY Cross Rate vs. Direct Frankfurter API

| Metric | Value |
| :--- | :--- |
| Comparison Date | 2026-12-11 |
| USD per 1 INR (Real Observation) | 0.010820 |
| JPY per 1 INR (Real Observation) | 1.744200 |
| Derived Cross Rate (`JPY/INR / USD/INR`) | 161.2015 JPY per USD |
| Direct Frankfurter Rate (`USD -> JPY`) | 161.2000 JPY per USD |
| Absolute Difference | 0.001479 JPY |
| Percentage Difference | +0.0009% |

---

## 6. Gap-Filled Calendar Days Summary

- **Record-level denominator:** total processed calendar records (`13,044`)
- **Date-level denominator:** total distinct calendar dates (`2,174`)

| Metric | Count | Percentage | Denominator |
| :--- | :---: | :---: | :--- |
| Total Processed Records | 13,044 | 100.00% | total processed calendar records |
| Real Observed Records | 9,144 | 70.10% | total processed calendar records |
| Forward-Filled Records | 3,882 | 29.76% | total processed calendar records |
| Unavailable Leading Records | 18 | 0.14% | total processed calendar records |
| Calendar Dates With >=1 Filled Row | 647 | 29.76% | total distinct calendar dates |
