"""
Interactive Currency Converter (Stretch Goal 1).

Reads processed exchange rates from `data/processed/exchange_rates.json`
without making any API requests and converts amounts between INR, USD,
EUR, GBP, JPY, AUD, and SGD using the latest common real observation date.
"""

import json
import math
import os
import sys

DEFAULT_JSON_PATH = os.path.join("data", "processed", "exchange_rates.json")
BASE_CURRENCY = "INR"
SUPPORTED_CURRENCIES = ("INR", "USD", "EUR", "GBP", "JPY", "AUD", "SGD")


def load_rates_data(json_path=DEFAULT_JSON_PATH):
    """Load processed exchange-rate records from JSON without making API calls."""
    if not os.path.exists(json_path):
        raise FileNotFoundError(
            f"Processed data file not found: '{json_path}'. Run 'python main.py' first."
        )

    try:
        with open(json_path, "r", encoding="utf-8") as json_file:
            records = json.load(json_file)
    except (OSError, ValueError) as error:
        raise ValueError(f"Could not read processed JSON '{json_path}': {error}") from error

    if not isinstance(records, list) or len(records) == 0:
        raise ValueError(
            f"Processed data file '{json_path}' is empty or invalid. Run 'python main.py' first."
        )

    return records


def build_rate_lookup(records):
    """
    Organize records into date -> {currency: rate} dictionaries.

    Returns (real_rates, available_rates) so real observations are preferred
    over forward-filled rows.
    """
    real_rates = {}
    available_rates = {}

    for row in records:
        if not isinstance(row, dict):
            continue

        date_str = row.get("date")
        currency = row.get("target_currency")
        rate = row.get("rate")
        is_available = row.get("is_available", rate is not None)
        is_filled = row.get("is_filled", False)

        if not date_str or not currency or not is_available:
            continue
        if isinstance(rate, bool) or not isinstance(rate, (int, float)):
            continue
        if not math.isfinite(rate) or rate <= 0:
            continue

        code = str(currency).strip().upper()
        if code not in available_rates.get(date_str, {}):
            if date_str not in available_rates:
                available_rates[date_str] = {}
            available_rates[date_str][code] = float(rate)

        if not is_filled:
            if date_str not in real_rates:
                real_rates[date_str] = {}
            real_rates[date_str][code] = float(rate)

    return real_rates, available_rates


def find_latest_common_date(rates_by_date, required_currencies):
    """Return the newest YYYY-MM-DD date that has rates for every required currency."""
    for date_str in sorted(rates_by_date.keys(), reverse=True):
        day_rates = rates_by_date[date_str]
        has_all = True
        for code in required_currencies:
            if code not in day_rates:
                has_all = False
                break
        if has_all:
            return date_str
    return None


def parse_amount(raw_value):
    """Validate and convert user amount input into a positive finite float."""
    cleaned = raw_value.strip()
    if not cleaned:
        raise ValueError("Amount cannot be empty.")

    try:
        amount = float(cleaned)
    except ValueError as error:
        raise ValueError(f"Invalid amount '{raw_value}'. Please enter a numeric value.") from error

    if not math.isfinite(amount) or amount <= 0:
        raise ValueError("Amount must be greater than zero.")

    return amount


def parse_currency(raw_code):
    """Validate and normalize a currency code against SUPPORTED_CURRENCIES."""
    code = raw_code.strip().upper()
    if code not in SUPPORTED_CURRENCIES:
        supported_text = ", ".join(SUPPORTED_CURRENCIES)
        raise ValueError(
            f"Unsupported currency '{raw_code.strip()}'. Choose from: {supported_text}."
        )
    return code


def convert_currency(amount, from_currency, to_currency, records):
    """Convert amount between any two supported currencies using latest common real rates."""
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(amount) or amount <= 0:
        raise ValueError("Amount must be a positive number.")

    src = parse_currency(from_currency)
    dst = parse_currency(to_currency)

    real_rates, available_rates = build_rate_lookup(records)

    if src == dst:
        latest_date = find_latest_common_date(real_rates, ()) or find_latest_common_date(
            available_rates, ()
        )
        if latest_date is None:
            raise ValueError("No valid exchange-rate dates found in processed data.")
        return {
            "amount": float(amount),
            "from_currency": src,
            "to_currency": dst,
            "converted_amount": float(amount),
            "rate_used": 1.0,
            "date": latest_date,
        }

    needed_currencies = []
    if src != BASE_CURRENCY:
        needed_currencies.append(src)
    if dst != BASE_CURRENCY:
        needed_currencies.append(dst)

    rate_source = real_rates
    rate_date = find_latest_common_date(real_rates, needed_currencies)
    if rate_date is None:
        rate_source = available_rates
        rate_date = find_latest_common_date(available_rates, needed_currencies)

    if rate_date is None:
        raise ValueError(
            f"No common available exchange-rate date found for {src} and {dst}."
        )

    day_rates = rate_source[rate_date]

    if src == BASE_CURRENCY:
        # 1. INR to target currency
        rate_used = day_rates[dst]
        converted_amount = float(amount) * rate_used
    elif dst == BASE_CURRENCY:
        # 2. Target currency to INR
        source_rate = day_rates[src]
        rate_used = 1.0 / source_rate
        converted_amount = float(amount) / source_rate
    else:
        # 3. Target currency to another target currency
        source_rate = day_rates[src]
        target_rate = day_rates[dst]
        rate_used = target_rate / source_rate
        converted_amount = float(amount) * rate_used

    return {
        "amount": float(amount),
        "from_currency": src,
        "to_currency": dst,
        "converted_amount": converted_amount,
        "rate_used": rate_used,
        "date": rate_date,
    }


def main(json_path=DEFAULT_JSON_PATH):
    """Run the interactive CLI currency converter and return an exit code."""
    print("===== Currency Converter =====\n")

    try:
        records = load_rates_data(json_path)
    except (FileNotFoundError, ValueError) as error:
        print(f"Error: {error}")
        return 1

    supported_list = ", ".join(SUPPORTED_CURRENCIES)

    try:
        raw_amount = input("Enter amount: ")
        amount = parse_amount(raw_amount)

        raw_from = input(f"From currency ({supported_list}): ")
        from_currency = parse_currency(raw_from)

        raw_to = input(f"To currency ({supported_list}): ")
        to_currency = parse_currency(raw_to)

        result = convert_currency(amount, from_currency, to_currency, records)
    except (EOFError, ValueError) as error:
        print(f"\nInvalid input: {error}")
        return 1

    print("\n===== Conversion Result =====\n")
    print(
        f"{result['amount']:.2f} {result['from_currency']} = "
        f"{result['converted_amount']:.4f} {result['to_currency']}"
    )
    print(f"Exchange rate used: 1 {result['from_currency']} = {result['rate_used']:.6f} {result['to_currency']}")
    print(f"Exchange rate date: {result['date']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
