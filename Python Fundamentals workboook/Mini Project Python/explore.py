"""
Milestone 2: API Exploration Warm-up Script (explore.py)

This standalone learning script demonstrates basic HTTP GET and POST requests
using the `requests` library. It is strictly for API exploration and is not
connected to the main Currency Exchange Rate Tracker pipeline.
"""

import requests

# Request timeout in seconds so the script never hangs on slow networks
REQUEST_TIMEOUT = 10


def explore_frankfurter_currencies():
    """Send a GET request to the Frankfurter currencies endpoint and display sample results."""
    print("=== 1. HTTP GET Demonstration (Frankfurter /currencies) ===")

    # Define the API endpoint URL for supported currencies
    url = "https://api.frankfurter.dev/v1/currencies"

    try:
        # Send an HTTP GET request with a 10-second timeout
        response = requests.get(url, timeout=REQUEST_TIMEOUT)

        # Print the HTTP status code returned by the server (200 means OK)
        print("Status Code:", response.status_code)

        # Stop and raise an error if the server returned a 4xx or 5xx status code
        response.raise_for_status()

        # Parse the JSON response body into a Python dictionary
        currencies = response.json()

        print("Total supported currencies:", len(currencies))
        print("\nSample currency codes and names:")

        # Loop through the dictionary and print the first 8 currencies
        count = 0
        for code, name in currencies.items():
            print(f"  {code}: {name}")
            count = count + 1
            if count == 8:
                break

        # Also check which of our six project target currencies are in the catalog
        project_targets = ["USD", "EUR", "GBP", "JPY", "AUD", "SGD"]
        print("\nProject target currency check:")
        for code in project_targets:
            if code in currencies:
                print(f"  {code}: Supported ({currencies[code]})")
            else:
                print(f"  {code}: NOT listed in Frankfurter /currencies")

    except requests.exceptions.Timeout:
        print("Error: The GET request timed out after", REQUEST_TIMEOUT, "seconds.")
    except requests.exceptions.HTTPError as error:
        print("HTTP Error during GET request:", error)
    except requests.exceptions.RequestException as error:
        print("Network error during GET request:", error)
    except ValueError:
        print("Error: The response body is not valid JSON.")


def explore_jsonplaceholder_post():
    """Send a POST request to JSONPlaceholder to demonstrate creating a resource."""
    print("\n=== 2. HTTP POST Demonstration (JSONPlaceholder /posts) ===")

    # Define the test API endpoint URL for creating a post
    url = "https://jsonplaceholder.typicode.com/posts"

    # Build a Python dictionary with the required payload fields
    sample_post = {
        "title": "Currency Exchange Rate Tracker - API Warmup",
        "body": "Testing a beginner-friendly HTTP POST request with requests.",
        "userId": 1,
    }

    try:
        # Send an HTTP POST request with the JSON payload and a 10-second timeout
        response = requests.post(url, json=sample_post, timeout=REQUEST_TIMEOUT)

        # Print the HTTP status code (201 means Created)
        print("Status Code:", response.status_code)

        # Check for HTTP errors (4xx or 5xx)
        response.raise_for_status()

        # Parse the JSON response returned by the server
        created_post = response.json()

        print("Response JSON:")
        for key, value in created_post.items():
            print(f"  {key}: {value}")

    except requests.exceptions.Timeout:
        print("Error: The POST request timed out after", REQUEST_TIMEOUT, "seconds.")
    except requests.exceptions.HTTPError as error:
        print("HTTP Error during POST request:", error)
    except requests.exceptions.RequestException as error:
        print("Network error during POST request:", error)
    except ValueError:
        print("Error: The response body is not valid JSON.")


def main():
    """Run both GET and POST warm-up demonstrations."""
    explore_frankfurter_currencies()
    explore_jsonplaceholder_post()


if __name__ == "__main__":
    main()
