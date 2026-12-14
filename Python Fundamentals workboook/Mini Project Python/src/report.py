"""
Business Analysis and Financial Reporting Module for Currency Exchange Rate Tracker.

Implements the six required financial and data-quality analyses using Core Python
data structures and Python's standard library (`statistics`, `datetime`, `json`, `os`),
and formats the results into a readable Markdown report (`report.md`).
"""

import datetime
import json
import logging
import os
import statistics

from src.exceptions import APIExtractionError
from src.extractors import fetch_with_retry, read_json_cache, write_json_cache

logger = logging.getLogger(__name__)

CONVERSION_AMOUNT_INR = 100000


def _to_date(value):
    """Normalize a datetime.date or YYYY-MM-DD string into a datetime.date object."""
    if isinstance(value, datetime.date) and not isinstance(value, datetime.datetime):
        return value
    return datetime.datetime.strptime(str(value), "%Y-%m-%d").date()


def _is_real_observation(record):
    """Return True only when a record is an observed real trading-day rate."""
    if not isinstance(record, dict):
        return False
    rate = record.get("rate")
    is_available = record.get("is_available", rate is not None)
    is_filled = record.get("is_filled", False)
    return bool(is_available) and (not bool(is_filled)) and (rate is not None)


def _subtract_calendar_months(year, month, months_back):
    """Return (year, month) after subtracting months_back calendar months."""
    total_months = (year * 12 + (month - 1)) - months_back
    new_year = total_months // 12
    new_month = (total_months % 12) + 1
    return new_year, new_month


def analyze_inr_movement(records):
    """
    Analysis 1: Calculate overall INR strengthening/weakening per currency and rank them.

    Excludes forward-filled and unavailable records. Since INR is the base currency,
    an increase in foreign units per 1 INR means INR strengthened.
    """
    real_by_currency = {}
    for record in records:
        if not _is_real_observation(record):
            continue
        currency = record["target_currency"]
        if currency not in real_by_currency:
            real_by_currency[currency] = []
        real_by_currency[currency].append((_to_date(record["date"]), float(record["rate"])))

    results = []
    insufficient = []

    for currency, observations in real_by_currency.items():
        ordered = sorted(observations, key=lambda item: item[0])
        if len(ordered) < 2:
            if len(ordered) == 1:
                only_date, only_rate = ordered[0]
                insufficient.append(
                    {
                        "target_currency": currency,
                        "start_date": only_date.isoformat(),
                        "end_date": only_date.isoformat(),
                        "start_rate": only_rate,
                        "end_rate": only_rate,
                        "pct_change": None,
                        "direction": "Insufficient data (only 1 real observation)",
                    }
                )
            continue

        start_date, start_rate = ordered[0]
        end_date, end_rate = ordered[-1]
        if start_rate <= 0:
            continue

        pct_change = ((end_rate - start_rate) / start_rate) * 100
        if pct_change > 0:
            direction = "Strengthened"
        elif pct_change < 0:
            direction = "Weakened"
        else:
            direction = "Unchanged"

        results.append(
            {
                "target_currency": currency,
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "start_rate": start_rate,
                "end_rate": end_rate,
                "pct_change": pct_change,
                "direction": direction,
            }
        )

    # Rank from highest positive pct_change (strongest INR) to lowest (weakest INR)
    ranked = sorted(results, key=lambda item: item["pct_change"], reverse=True)
    for index, item in enumerate(ranked, start=1):
        item["rank"] = index

    return {
        "ranked": ranked,
        "insufficient": sorted(insufficient, key=lambda item: item["target_currency"]),
    }


def analyze_volatility(records):
    """
    Analysis 2: Compute sample standard deviation (statistics.stdev) of daily % changes.

    Excludes Filled, Unavailable, and No History records, and requires at least 2 valid
    daily percentage-change observations per currency.
    """
    changes_by_currency = {}
    all_currencies = set()

    for record in records:
        if not isinstance(record, dict) or "target_currency" not in record:
            continue
        currency = record["target_currency"]
        all_currencies.add(currency)

        if not _is_real_observation(record):
            continue
        if record.get("classification") in ("Filled", "Unavailable", "No History"):
            continue
        pct_change = record.get("pct_change")
        if pct_change is None:
            continue

        if currency not in changes_by_currency:
            changes_by_currency[currency] = []
        changes_by_currency[currency].append(float(pct_change))

    entries = []
    sufficient = []

    for currency in sorted(all_currencies):
        values = changes_by_currency.get(currency, [])
        if len(values) >= 2:
            stdev_val = statistics.stdev(values)
            entry = {
                "target_currency": currency,
                "observation_count": len(values),
                "stdev_pct": stdev_val,
                "status": "ok",
            }
            sufficient.append(entry)
            entries.append(entry)
        else:
            entries.append(
                {
                    "target_currency": currency,
                    "observation_count": len(values),
                    "stdev_pct": None,
                    "status": "Insufficient data (requires >= 2 observations)",
                }
            )

    ranked_sufficient = sorted(sufficient, key=lambda item: item["stdev_pct"], reverse=True)
    most_volatile = ranked_sufficient[0]["target_currency"] if ranked_sufficient else None

    return {
        "method": "sample standard deviation (statistics.stdev, n - 1 denominator)",
        "most_volatile": most_volatile,
        "ranked": ranked_sufficient,
        "all_currencies": entries,
    }


def analyze_big_moves_per_year(records):
    """
    Analysis 3: Count Big Move days per target currency and calendar year.

    Excludes filled and unavailable records and derives the year from each record's date.
    """
    currencies = set()
    years = set()
    counts = {}

    for record in records:
        if not isinstance(record, dict) or "target_currency" not in record or "date" not in record:
            continue
        currency = record["target_currency"]
        rec_date = _to_date(record["date"])
        year = rec_date.year

        currencies.add(currency)
        years.add(year)

        if currency not in counts:
            counts[currency] = {}
        if year not in counts[currency]:
            counts[currency][year] = 0

        if _is_real_observation(record) and record.get("classification") == "Big Move":
            counts[currency][year] += 1

    sorted_currencies = sorted(currencies)
    sorted_years = sorted(years)

    matrix = {}
    totals = {}
    for currency in sorted_currencies:
        matrix[currency] = {}
        total = 0
        for year in sorted_years:
            val = counts.get(currency, {}).get(year, 0)
            matrix[currency][year] = val
            total += val
        totals[currency] = total

    return {
        "currencies": sorted_currencies,
        "years": sorted_years,
        "counts_by_currency": matrix,
        "totals_by_currency": totals,
    }


def analyze_best_usd_conversion(records, end_date, amount_inr=CONVERSION_AMOUNT_INR):
    """
    Analysis 4: Find best and worst USD conversion days per month for the last 12 months.

    Uses actual USD observations only (excluding filled and unavailable rows) across the
    12 calendar months ending on end_date's month.
    """
    end_dt = _to_date(end_date)
    months_list = []
    for offset in range(11, -1, -1):
        yr, mo = _subtract_calendar_months(end_dt.year, end_dt.month, offset)
        months_list.append(f"{yr:04d}-{mo:02d}")

    window_start_year, window_start_month = _subtract_calendar_months(end_dt.year, end_dt.month, 11)
    window_start = datetime.date(window_start_year, window_start_month, 1)

    usd_by_month = {}
    for month_key in months_list:
        usd_by_month[month_key] = []

    for record in records:
        if not _is_real_observation(record):
            continue
        if record.get("target_currency") != "USD":
            continue

        rec_date = _to_date(record["date"])
        if rec_date < window_start or rec_date > end_dt:
            continue

        month_key = rec_date.strftime("%Y-%m")
        if month_key in usd_by_month:
            rate = float(record["rate"])
            usd_amount = amount_inr * rate
            usd_by_month[month_key].append((rec_date, rate, usd_amount))

    monthly_results = []
    for month_key in months_list:
        observations = sorted(usd_by_month[month_key], key=lambda item: item[0])
        if not observations:
            monthly_results.append(
                {
                    "month": month_key,
                    "best_date": None,
                    "best_rate": None,
                    "best_usd": None,
                    "worst_date": None,
                    "worst_rate": None,
                    "worst_usd": None,
                    "difference_usd": None,
                    "status": "No real USD observations",
                }
            )
            continue

        best_obs = max(observations, key=lambda item: item[2])
        worst_obs = min(observations, key=lambda item: item[2])
        monthly_results.append(
            {
                "month": month_key,
                "best_date": best_obs[0].isoformat(),
                "best_rate": best_obs[1],
                "best_usd": best_obs[2],
                "worst_date": worst_obs[0].isoformat(),
                "worst_rate": worst_obs[1],
                "worst_usd": worst_obs[2],
                "difference_usd": best_obs[2] - worst_obs[2],
                "status": "ok",
            }
        )

    return {
        "amount_inr": amount_inr,
        "window_start": window_start.isoformat(),
        "window_end": end_dt.isoformat(),
        "months": monthly_results,
    }


def fetch_direct_usd_jpy_rate(config, comparison_date=None, request_func=None, polite_delay=0.0):
    """
    Fetch (and optionally cache) a direct USD -> JPY rate from the Frankfurter API.

    Uses /latest?base=USD&symbols=JPY when comparison_date is None, or
    /<YYYY-MM-DD>?base=USD&symbols=JPY when a specific date is given.
    """
    raw_dir = config.get("raw_data_dir", os.path.join("data", "raw"))
    date_part = _to_date(comparison_date).isoformat() if comparison_date is not None else "latest"
    cache_label = (
        date_part
        if comparison_date is not None
        else f"latest_{_to_date(config['end_date']).isoformat()}"
    )
    cache_path = os.path.join(raw_dir, f"cross_rate_USD_JPY_{cache_label}.json")

    if config.get("use_cache"):
        cached = read_json_cache(cache_path, required_keys=("base", "date", "rates"))
        if cached is not None:
            logger.info("Loaded direct USD->JPY rate from cache: %s", cache_path)
            return cached

    base_url = config["api_base_url"].rstrip("/")
    url = f"{base_url}/{date_part}"
    params = {"base": "USD", "symbols": "JPY"}
    payload = fetch_with_retry(
        url=url,
        params=params,
        timeout=config.get("request_timeout", 10),
        polite_delay=polite_delay,
        request_func=request_func,
    )

    if "date" not in payload or not isinstance(payload.get("rates"), dict) or "JPY" not in payload["rates"]:
        raise APIExtractionError(
            f"Malformed direct USD->JPY response from {url}: missing 'date' or 'rates.JPY'."
        )

    if config.get("use_cache"):
        write_json_cache(cache_path, payload)

    return payload


def analyze_usd_jpy_cross_rate(records, direct_payload):
    """
    Analysis 5: Compute USD->JPY cross rate from INR data and compare on the same date.

    Formula: JPY per USD = JPY per INR / USD per INR.
    Never substitutes an unrelated date if a matching real observation is unavailable.
    """
    if not isinstance(direct_payload, dict) or "date" not in direct_payload:
        return {
            "status": "unavailable",
            "reason": "Direct USD->JPY API payload is missing or invalid.",
            "date": None,
            "usd_per_inr": None,
            "jpy_per_inr": None,
            "derived_rate": None,
            "direct_rate": None,
            "absolute_diff": None,
            "pct_diff": None,
        }

    rates_dict = direct_payload.get("rates")
    if not isinstance(rates_dict, dict) or "JPY" not in rates_dict or rates_dict["JPY"] is None:
        return {
            "status": "unavailable",
            "reason": "Direct USD->JPY API payload is missing JPY rate.",
            "date": str(direct_payload["date"]),
            "usd_per_inr": None,
            "jpy_per_inr": None,
            "derived_rate": None,
            "direct_rate": None,
            "absolute_diff": None,
            "pct_diff": None,
        }

    target_date = _to_date(direct_payload["date"])
    direct_rate = float(rates_dict["JPY"])
    if direct_rate <= 0:
        return {
            "status": "unavailable",
            "reason": "Direct USD->JPY rate must be positive.",
            "date": target_date.isoformat(),
            "usd_per_inr": None,
            "jpy_per_inr": None,
            "derived_rate": None,
            "direct_rate": None,
            "absolute_diff": None,
            "pct_diff": None,
        }

    usd_per_inr = None
    jpy_per_inr = None
    for record in records:
        if not _is_real_observation(record):
            continue
        if _to_date(record["date"]) != target_date:
            continue
        if record["target_currency"] == "USD":
            usd_per_inr = float(record["rate"])
        elif record["target_currency"] == "JPY":
            jpy_per_inr = float(record["rate"])

    if usd_per_inr is None or jpy_per_inr is None or usd_per_inr <= 0:
        return {
            "status": "no_matching_date",
            "reason": (
                f"Missing real USD or JPY INR-based observation on {target_date.isoformat()}."
            ),
            "date": target_date.isoformat(),
            "usd_per_inr": usd_per_inr,
            "jpy_per_inr": jpy_per_inr,
            "derived_rate": None,
            "direct_rate": direct_rate,
            "absolute_diff": None,
            "pct_diff": None,
        }

    derived_rate = jpy_per_inr / usd_per_inr
    absolute_diff = abs(derived_rate - direct_rate)
    pct_diff = ((derived_rate - direct_rate) / direct_rate) * 100

    return {
        "status": "ok",
        "reason": None,
        "date": target_date.isoformat(),
        "usd_per_inr": usd_per_inr,
        "jpy_per_inr": jpy_per_inr,
        "derived_rate": derived_rate,
        "direct_rate": direct_rate,
        "absolute_diff": absolute_diff,
        "pct_diff": pct_diff,
    }


def analyze_gap_filling(records):
    """
    Analysis 6: Summarize forward-filled and unavailable calendar records and percentages.

    Record-level percentages use total processed records as the denominator.
    Calendar-date percentage uses total distinct calendar dates as the denominator.
    """
    total_records = len(records)
    filled_records = 0
    unavailable_records = 0
    real_records = 0

    all_dates = set()
    dates_with_filled = set()

    for record in records:
        if not isinstance(record, dict):
            continue
        if "date" in record:
            rec_date = _to_date(record["date"])
            all_dates.add(rec_date)

        is_available = record.get("is_available", record.get("rate") is not None)
        is_filled = record.get("is_filled", False)

        if not is_available:
            unavailable_records += 1
        elif is_filled:
            filled_records += 1
            if "date" in record:
                dates_with_filled.add(_to_date(record["date"]))
        else:
            real_records += 1

    if total_records > 0:
        filled_percentage = (filled_records / total_records) * 100
        unavailable_percentage = (unavailable_records / total_records) * 100
    else:
        filled_percentage = 0.0
        unavailable_percentage = 0.0

    total_calendar_dates = len(all_dates)
    filled_calendar_dates = len(dates_with_filled)
    if total_calendar_dates > 0:
        filled_dates_percentage = (filled_calendar_dates / total_calendar_dates) * 100
    else:
        filled_dates_percentage = 0.0

    return {
        "total_records": total_records,
        "real_records": real_records,
        "filled_records": filled_records,
        "unavailable_records": unavailable_records,
        "filled_percentage": filled_percentage,
        "unavailable_percentage": unavailable_percentage,
        "total_calendar_dates": total_calendar_dates,
        "filled_calendar_dates": filled_calendar_dates,
        "filled_dates_percentage": filled_dates_percentage,
        "record_denominator": "total processed calendar records",
        "date_denominator": "total distinct calendar dates",
    }


def run_all_analyses(records, config, direct_usd_jpy_payload=None, request_func=None):
    """Run all six business analyses and return a single structured results dictionary."""
    if direct_usd_jpy_payload is None and records:
        try:
            direct_usd_jpy_payload = fetch_direct_usd_jpy_rate(
                config,
                request_func=request_func,
            )
        except APIExtractionError as error:
            logger.warning("Could not fetch direct USD->JPY rate: %s", error)
            direct_usd_jpy_payload = None

    return {
        "inr_movement": analyze_inr_movement(records),
        "volatility": analyze_volatility(records),
        "big_moves": analyze_big_moves_per_year(records),
        "best_usd_conversion": analyze_best_usd_conversion(records, config["end_date"]),
        "cross_rate": analyze_usd_jpy_cross_rate(records, direct_usd_jpy_payload),
        "gap_filling": analyze_gap_filling(records),
    }


def format_report_markdown(analyses, config):
    """Format all six business analyses into a clear, readable Markdown report."""
    lines = [
        "# Currency Exchange Rate Tracker — Financial Analysis Report",
        "",
        f"- **Base Currency:** `{config['base_currency']}`",
        f"- **Target Currencies:** `{', '.join(config['targets'])}`",
        f"- **Requested Date Range:** `{_to_date(config['start_date']).isoformat()}` to `{_to_date(config['end_date']).isoformat()}`",
        f"- **Generated At:** `{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}`",
        "",
        "---",
        "",
        "## 1. INR Strengthening and Weakening Since 2021-01-01",
        "",
        "Calculated using the first and last available **real** trading-day observations per currency (excluding forward-filled and unavailable rows). Positive percentage change indicates INR strengthened.",
        "",
    ]

    inr_data = analyses["inr_movement"]
    if not inr_data["ranked"] and not inr_data["insufficient"]:
        lines.append("No real exchange-rate observations available for Analysis 1.")
    else:
        if inr_data["ranked"]:
            lines.extend(
                [
                    "| Rank | Currency | First Real Date | Start Rate | Last Real Date | End Rate | % Change | INR Movement |",
                    "| :---: | :--- | :--- | :---: | :--- | :---: | :---: | :--- |",
                ]
            )
            for row in inr_data["ranked"]:
                lines.append(
                    f"| {row['rank']} | {row['target_currency']} | {row['start_date']} | "
                    f"{row['start_rate']:.6f} | {row['end_date']} | {row['end_rate']:.6f} | "
                    f"{row['pct_change']:+.2f}% | {row['direction']} |"
                )
        for item in inr_data["insufficient"]:
            lines.append(
                f"- `{item['target_currency']}`: {item['direction']} (on {item['start_date']}: {item['start_rate']:.6f})."
            )

    lines.extend(["", "---", "", "## 2. Most Volatile Currency", ""])
    vol = analyses["volatility"]
    lines.append(f"- **Statistical Method:** {vol['method']}")
    if vol["most_volatile"] is None:
        lines.append("- **Result:** Insufficient data (requires at least 2 valid real daily percentage changes per currency).")
    else:
        lines.append(f"- **Most Volatile Currency:** **{vol['most_volatile']}**")
    lines.append("")
    if vol["all_currencies"]:
        lines.extend(
            [
                "| Currency | Valid % Change Observations | Std Dev (Daily %) | Status |",
                "| :--- | :---: | :---: | :--- |",
            ]
        )
        for item in vol["all_currencies"]:
            stdev_str = f"{item['stdev_pct']:.4f}%" if item["stdev_pct"] is not None else "N/A"
            lines.append(
                f"| {item['target_currency']} | {item['observation_count']} | {stdev_str} | {item['status']} |"
            )

    lines.extend(["", "---", "", "## 3. Big Move Days Per Currency, Per Year", ""])
    bm = analyses["big_moves"]
    if not bm["currencies"] or not bm["years"]:
        lines.append("No records available to count Big Move days.")
    else:
        header = "| Currency | " + " | ".join(str(y) for y in bm["years"]) + " | Total |"
        separator = "| :--- | " + " | ".join(":---:" for _ in bm["years"]) + " | :---: |"
        lines.extend([header, separator])
        for currency in bm["currencies"]:
            year_cells = " | ".join(str(bm["counts_by_currency"][currency][y]) for y in bm["years"])
            lines.append(
                f"| {currency} | {year_cells} | {bm['totals_by_currency'][currency]} |"
            )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 4. Best & Worst Days to Convert ₹1,00,000 to USD (Last 12 Months)",
            "",
        ]
    )
    conv = analyses["best_usd_conversion"]
    lines.append(
        f"Window: `{conv['window_start']}` to `{conv['window_end']}` using real USD observations (`{conv['amount_inr']:,} INR * INR_to_USD_rate`)."
    )
    lines.append("")
    lines.extend(
        [
            "| Month | Best Date | Best USD | Worst Date | Worst USD | Difference (USD) |",
            "| :--- | :--- | :---: | :--- | :---: | :---: |",
        ]
    )
    for m in conv["months"]:
        if m["status"] != "ok":
            lines.append(f"| {m['month']} | No data | N/A | No data | N/A | N/A |")
        else:
            lines.append(
                f"| {m['month']} | {m['best_date']} | ${m['best_usd']:,.2f} | "
                f"{m['worst_date']} | ${m['worst_usd']:,.2f} | ${m['difference_usd']:,.2f} |"
            )

    lines.extend(["", "---", "", "## 5. USD to JPY Cross Rate vs. Direct Frankfurter API", ""])
    cr = analyses["cross_rate"]
    if cr["status"] == "ok":
        lines.extend(
            [
                "| Metric | Value |",
                "| :--- | :--- |",
                f"| Comparison Date | {cr['date']} |",
                f"| USD per 1 INR (Real Observation) | {cr['usd_per_inr']:.6f} |",
                f"| JPY per 1 INR (Real Observation) | {cr['jpy_per_inr']:.6f} |",
                f"| Derived Cross Rate (`JPY/INR / USD/INR`) | {cr['derived_rate']:.4f} JPY per USD |",
                f"| Direct Frankfurter Rate (`USD -> JPY`) | {cr['direct_rate']:.4f} JPY per USD |",
                f"| Absolute Difference | {cr['absolute_diff']:.6f} JPY |",
                f"| Percentage Difference | {cr['pct_diff']:+.4f}% |",
            ]
        )
    else:
        lines.append(f"- **Status:** {cr['status']} — {cr['reason']}")

    lines.extend(["", "---", "", "## 6. Gap-Filled Calendar Days Summary", ""])
    gf = analyses["gap_filling"]
    lines.extend(
        [
            f"- **Record-level denominator:** {gf['record_denominator']} (`{gf['total_records']:,}`)",
            f"- **Date-level denominator:** {gf['date_denominator']} (`{gf['total_calendar_dates']:,}`)",
            "",
            "| Metric | Count | Percentage | Denominator |",
            "| :--- | :---: | :---: | :--- |",
            f"| Total Processed Records | {gf['total_records']:,} | 100.00% | {gf['record_denominator']} |",
            f"| Real Observed Records | {gf['real_records']:,} | {(gf['real_records'] / gf['total_records'] * 100) if gf['total_records'] else 0.0:.2f}% | {gf['record_denominator']} |",
            f"| Forward-Filled Records | {gf['filled_records']:,} | {gf['filled_percentage']:.2f}% | {gf['record_denominator']} |",
            f"| Unavailable Leading Records | {gf['unavailable_records']:,} | {gf['unavailable_percentage']:.2f}% | {gf['record_denominator']} |",
            f"| Calendar Dates With >=1 Filled Row | {gf['filled_calendar_dates']:,} | {gf['filled_dates_percentage']:.2f}% | {gf['date_denominator']} |",
            "",
        ]
    )

    return "\n".join(lines)


def generate_report(
    records,
    config,
    output_path="report.md",
    direct_usd_jpy_payload=None,
    request_func=None,
):
    """Run all six analyses and write the Markdown report to output_path."""
    analyses = run_all_analyses(
        records,
        config,
        direct_usd_jpy_payload=direct_usd_jpy_payload,
        request_func=request_func,
    )
    markdown_text = format_report_markdown(analyses, config)

    parent_dir = os.path.dirname(os.path.abspath(output_path))
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as report_file:
        report_file.write(markdown_text)

    logger.info("Generated financial analysis report at: %s", output_path)
    return {
        "report_path": output_path,
        "analyses": analyses,
    }


def generate_report_from_file(
    processed_json_path,
    config,
    output_path="report.md",
    direct_usd_jpy_payload=None,
    request_func=None,
):
    """Load processed JSON records from disk and generate the Markdown report."""
    with open(processed_json_path, "r", encoding="utf-8") as json_file:
        records = json.load(json_file)

    return generate_report(
        records,
        config,
        output_path=output_path,
        direct_usd_jpy_payload=direct_usd_jpy_payload,
        request_func=request_func,
    )
