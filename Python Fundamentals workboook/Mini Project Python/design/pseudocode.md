# Pseudocode: Daily Percentage Change & Movement Classification (Milestone 1)

This document defines the beginner-friendly, language-independent business rule for calculating daily percentage changes and classifying daily currency movements using **Core Python** concepts (lists, dictionaries, loops, and conditional logic).

---

## Inputs and Outputs

### Inputs
- **`records`**: A collection of gap-filled exchange rate records using the processed dataset schema. Each record contains:
  - `date` *(Calendar date, e.g., `2021-01-06`)*
  - `target_currency` *(3-letter target currency code in the processed schema, e.g., `"USD"`, `"JPY"`)*
  - `rate` *(Positive numeric exchange rate, or `NULL` if no prior rate exists on a leading missing calendar date)*
  - `is_filled` *(Boolean: `TRUE` if forward-filled or missing on a non-trading day, `FALSE` if observed on a real trading day)*
- **`currencies`**: The list of target currencies to process (`["USD", "EUR", "GBP", "JPY", "AUD", "SGD"]`).

### Outputs
- **`classified_records`**: A collection of enriched records, where each record retains its original fields (`date`, `target_currency`, `rate`, `is_filled`, etc.) plus:
  - `pct_change` *(Numeric signed percentage change from the previous real trading day, or `NULL` when not applicable)*
  - `classification` *(Text label: `"Big move"`, `"Notable"`, `"Stable"`, `"No history"`, `"Filled"`, or `"Unavailable"`)*

---

## Pseudocode

```text
ALGORITHM ClassifyDailyCurrencyMovements

INPUT:
    records     // Collection of exchange rate rows (date, target_currency, rate, is_filled)
    currencies  // List of target currency codes

OUTPUT:
    classified_records  // Enriched rows with pct_change and classification

BEGIN
    // ------------------------------------------------------------
    // 1. INITIALIZATION
    // ------------------------------------------------------------
    SET BIG_MOVE_THRESHOLD ← 1.0     // >= 1.0% absolute daily change
    SET NOTABLE_THRESHOLD  ← 0.5     // >= 0.5% and < 1.0% absolute daily change

    // Store final enriched output rows
    SET classified_records ← empty list

    // ------------------------------------------------------------
    // 2. ITERATE THROUGH EACH CURRENCY IN CHRONOLOGICAL ORDER
    // ------------------------------------------------------------
    FOR EACH currency IN currencies DO

        // Filter records belonging only to the current target_currency
        // (local loop variable remains "currency"; schema field is "target_currency")
        SET currency_rows ← all rows in records WHERE row.target_currency == currency

        // Sort strictly from oldest date to newest date so comparisons
        // always look backward to the most recent prior trading day
        SORT currency_rows BY date ASCENDING

        // Reset tracking for each currency so one currency's rate
        // never leaks into another currency's calculation
        SET previous_real_rate ← NULL

        // --------------------------------------------------------
        // 3. ITERATE THROUGH EACH DATE FOR THIS CURRENCY
        // --------------------------------------------------------
        FOR EACH row IN currency_rows DO

            // Copy existing fields into an output record
            SET output_row ← copy of row

            // ----------------------------------------------------
            // CASE A: Leading missing date with no prior rate
            // Rule: Never invent a rate during forward-filling.
            //       Keep rate as NULL, mark row as Unavailable,
            //       and exclude from pct_change & financial analysis.
            // ----------------------------------------------------
            IF row.rate == NULL THEN
                SET output_row.pct_change     ← NULL
                SET output_row.classification ← "Unavailable"

                // IMPORTANT: previous_real_rate remains NULL / unchanged.
                // Downstream analysis filters out rows where rate == NULL
                // (or classification == "Unavailable").

            // ----------------------------------------------------
            // CASE B: Gap-filled row (weekend or ECB holiday)
            // Rule: Filled rows must NEVER be classified as
            //       Big move, Notable, or Stable.
            // ----------------------------------------------------
            ELSE IF row.is_filled == TRUE THEN
                SET output_row.pct_change     ← NULL
                SET output_row.classification ← "Filled"

                // IMPORTANT: Do NOT update previous_real_rate here.
                // On the next real trading day, we must compare against
                // the last REAL trading day's rate, not a filled row.

            // ----------------------------------------------------
            // CASE C: Real trading day (is_filled == FALSE and rate != NULL)
            // ----------------------------------------------------
            ELSE
                // Subcase C1: First real trading day (no prior real rate yet)
                IF previous_real_rate == NULL THEN
                    SET output_row.pct_change     ← NULL
                    SET output_row.classification ← "No history"

                // Subcase C2: Subsequent real trading day
                ELSE
                    // Calculate signed percentage change against previous real rate
                    SET pct_change ← ((row.rate - previous_real_rate) / previous_real_rate) * 100

                    // Use absolute value (magnitude) for threshold classification,
                    // while storing the signed pct_change for direction visibility
                    SET abs_change ← ABSOLUTE_VALUE(pct_change)

                    // Apply exact threshold boundaries
                    IF abs_change >= BIG_MOVE_THRESHOLD THEN
                        SET classification ← "Big move"
                    ELSE IF abs_change >= NOTABLE_THRESHOLD THEN
                        // Reached only when 0.5 <= abs_change < 1.0
                        SET classification ← "Notable"
                    ELSE
                        // Reached only when abs_change < 0.5
                        SET classification ← "Stable"
                    END IF

                    SET output_row.pct_change     ← pct_change
                    SET output_row.classification ← classification
                END IF

                // IMPORTANT: Update previous_real_rate ONLY on real trading days
                SET previous_real_rate ← row.rate
            END IF

            // Append completed record to final output
            APPEND output_row TO classified_records

        END FOR

    END FOR

    RETURN classified_records
END
```

---

## Worked Example (`JPY`, Base = `INR`)

Assume the calendar slice for `JPY` starts on `2021-01-05` (with no prior rate available yet, so `rate = NULL`), followed by real trading days from `2021-01-06` (Wednesday) through `2021-01-11` (Monday), where Saturday (`2021-01-09`) and Sunday (`2021-01-10`) are gap-filled using Friday's rate:

| Date | Day | `target_currency` | Rate | `is_filled` | `previous_real_rate` Used | Calculation | `pct_change` | `classification` | `previous_real_rate` After Step |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- | :---: | :--- | :---: |
| `2021-01-05` | Tue | `JPY` | `NULL` | `TRUE` | `NULL` | Leading missing date (no prior rate to carry forward) | `NULL` | **`Unavailable`** | `NULL` *(unchanged)* |
| `2021-01-06` | Wed | `JPY` | `1.4000` | `FALSE` | `NULL` | First real trading day (no prior rate) | `NULL` | **`No history`** | `1.4000` |
| `2021-01-07` | Thu | `JPY` | `1.4050` | `FALSE` | `1.4000` | `((1.4050 - 1.4000) / 1.4000) * 100 = +0.3571%` (`\|0.36%\| < 0.5%`) | `+0.36%` | **`Stable`** | `1.4050` |
| `2021-01-08` | Fri | `JPY` | `1.4150` | `FALSE` | `1.4050` | `((1.4150 - 1.4050) / 1.4050) * 100 = +0.7117%` (`0.5% <= \|0.71%\| < 1.0%`) | `+0.71%` | **`Notable`** | `1.4150` |
| `2021-01-09` | Sat | `JPY` | `1.4150` | `TRUE` | `1.4150` | Skipped (`is_filled = TRUE`) | `NULL` | **`Filled`** | `1.4150` *(unchanged)* |
| `2021-01-10` | Sun | `JPY` | `1.4150` | `TRUE` | `1.4150` | Skipped (`is_filled = TRUE`) | `NULL` | **`Filled`** | `1.4150` *(unchanged)* |
| `2021-01-11` | Mon | `JPY` | `1.3950` | `FALSE` | `1.4150` | `((1.3950 - 1.4150) / 1.4150) * 100 = -1.4134%` (`\|-1.41%\| >= 1.0%`) | `-1.41%` | **`Big move`** | `1.3950` |

### Key Takeaways Demonstrated by the Example
1. **Leading unavailable dates:** `2021-01-05` has no prior rate, so no rate is invented (`rate = NULL`); it is marked **`Unavailable`** and excluded from percentage-change calculations and financial analysis (baseline return, volatility, `Big move` counts, conversion amounts, and cross-rate math).
2. **First day safety:** `2021-01-06` is the first real trading day and is labeled **`No history`** rather than `0%` / `Stable`.
3. **Filled rows are excluded:** `2021-01-09` and `2021-01-10` are labeled **`Filled`** with `pct_change = NULL`, so weekend carry-forward rates never inflate `Stable` counts.
4. **Monday compares to Friday:** On `2021-01-11`, the rate (`1.3950`) is compared against `previous_real_rate = 1.4150` from Friday (`2021-01-08`) because `previous_real_rate` is only updated when `is_filled == FALSE` and `rate != NULL`.
5. **Magnitude vs. direction:** `-1.41%` has an absolute change of `1.41% >= 1.0%`, so it is classified as **`Big move`** while keeping the negative sign in `pct_change`.
