# End-to-End Pipeline Flowchart

```mermaid
flowchart TD
    START(["Start (main.py)"]) --> CFG["Load .env Config & Init Logging"]
    CFG --> CURR{"Valid /currencies & All Targets Supported?"}
    CURR -->|No| ERR_CURR["Raise UnknownCurrencyError & Abort"]
    ERR_CURR --> FAIL(["End (Failed)"])

    CURR -->|Yes| YEARS["Loop Yearly Windows (2021 to Today)"]
    YEARS --> CACHE{"USE_CACHE=true & Year Cached?"}
    CACHE -->|Yes| LOAD_RAW["Load Raw JSON from data/raw/"]
    CACHE -->|No| API["Fetch API (10s Timeout, 2/4/8s Retries, 429 Wait)"]
    API -->|Fail| ERR_API["Raise APIExtractionError & Abort"]
    ERR_API --> FAIL
    API -->|200 OK| SAVE_RAW["Save Raw JSON to data/raw/"]
    SAVE_RAW --> LOAD_RAW
    LOAD_RAW --> MORE_Y{"More Years?"}
    MORE_Y -->|Yes| YEARS

    MORE_Y -->|No| FLATTEN["Flatten JSON & Validate Rows"]
    FLATTEN --> ANY_OK{"Any Valid In-Range Rows?"}
    ANY_OK -->|No| SAVE_REJ_ONLY["Save rejected_records.json & Raise DataValidationError"]
    SAVE_REJ_ONLY --> FAIL

    ANY_OK -->|Yes| CLEAN["Filter Dates & Deduplicate"]
    CLEAN --> FILL["Generate Full Calendar & Forward-Fill Gaps"]
    FILL --> CLASS["Compute % Change vs Previous Real Rate & Classify"]
    CLASS --> LOAD["Save CSV, JSON & Rejected Atomically"]
    LOAD --> ANALYZE["Run 6 Business Analyses & Write report.md"]
    ANALYZE --> OK(["End (Success)"])
```

## Key Decision Points
- **Pre-flight currency check:** Stops with `UnknownCurrencyError` before any historical API call if a target code is unsupported.
- **Cache vs. API:** Loads `data/raw/*.json` offline when `USE_CACHE=true` and files exist; otherwise fetches with retries (`2s`, `4s`, `8s`, and `Retry-After` on HTTP `429`).
- **All-invalid guard:** If all rows fail validation, `rejected_records.json` is saved for inspection and the pipeline aborts without writing empty CSV/JSON outputs.
- **Real vs. filled vs. unavailable:** Leading missing dates stay `Unavailable` (`rate=None`), weekend/holiday gaps become `Filled` (`pct_change=None`), and `%` change compares consecutive real trading days only.
