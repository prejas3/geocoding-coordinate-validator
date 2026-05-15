# Geocoding Coordinate Validator 2.5

Streamlit app for validating geographic coordinates from XLSX, CSV, or JSON files with a local SQLite cache and interchangeable geocoding providers.

## Main Features

- Reads `.xlsx`, `.csv`, and `.json` files.
- Detects address-related columns by English keywords instead of requiring one rigid Excel template.
- Lets the user confirm or adjust column mapping before validation.
- Supports these providers:
  - Geoapify
  - Google Geocoding
  - HERE Geocoding
  - Mapbox Geocoding
  - Trimble Maps / PC*MILER endpoint scaffold
- Keeps a provider-aware local cache in `geoapify_cache.sqlite`.
- Runs a pre-check before API calls.
- Validates postal-code formats for European countries.
- Detects fixable postal-code issues, including Polish 4-digit values that often mean Excel removed a leading zero.
- Recognizes both 2-letter and 3-letter country codes for supported European countries, for example `PL` and `POL`, `DE` and `DEU`.
- Lets the user choose postal-code output format: standard country format or compact format without separators.
- Can export a fixed input workbook with postal-code fixes applied.
- Can export fixed input as XLSX or CSV. XLSX is recommended for Excel users because it preserves leading zeros more reliably.
- Allows custom OK/CHECK/BAD distance thresholds and match/confidence rules.
- UI language selector: English by default, Polish available.
- Exports validation results and pre-check report to Excel.
- Supports project/session IDs so exports can be limited to one project or validation stage.
- Stores validation session rows separately from the geocoding cache.
- Allows selecting previous sessions/projects by Session ID and session name, then exporting or continuing them.
- Can save local API-key profiles per provider in `geoapify_cache.sqlite`.
- Groups the UI into labeled workflow sections.
- Lets the user validate only a row range, search result, pre-check status group, or cache group.
- Adds case-insensitive search to preview, pre-check, previous sessions, and results.
- Adds Google Maps links for original point, API point, and original-vs-API comparison.
- Highlights result statuses and distance values in the results view.
- Allows manual input editing before pre-check, useful for missing latitude/longitude values.
- Can generate `change_shipping_location_YYYYMMDD.xml` from validated API coordinates.

## Input Data

The app tries to map columns by keywords such as:

- `address`, `street`, `street name`, `road`
- `city`, `town`, `locality`
- `postal code`, `postcode`, `zip`, `zip code`
- `country`, `country code`
- `latitude`, `lat`
- `longitude`, `lon`, `lng`

Required mapped fields:

- Street / Address
- City
- Postal Code
- Country Code
- Latitude
- Longitude

`Location ID` is optional.

## Pre-check and Postal-code Fixes

Before calling any geocoding API, the app checks:

- required mapped fields,
- latitude and longitude format,
- missing latitude/longitude values,
- zero latitude/longitude placeholders,
- coordinate ranges,
- country-specific European postal-code format,
- fixable postal-code formatting issues.

The postal-code validation is format-based. It does not verify that a code exists in an official postal-code database.

European postal-code rules are included for common ISO country codes such as:

`AL`, `AD`, `AT`, `BA`, `BE`, `BG`, `BY`, `CH`, `CY`, `CZ`, `DE`, `DK`, `EE`, `ES`, `FI`, `FO`, `FR`, `GB`, `GG`, `GI`, `GR`, `HR`, `HU`, `IE`, `IM`, `IS`, `IT`, `JE`, `LI`, `LT`, `LU`, `LV`, `MC`, `MD`, `ME`, `MK`, `MT`, `NL`, `NO`, `PL`, `PT`, `RO`, `RS`, `RU`, `SE`, `SI`, `SK`, `SM`, `TR`, `UA`, `VA`, `XK`.

Postal-code fixes currently focus on safe normalization. In the sidebar, **Postal code format** controls whether fixes are written in the standard country format or as compact values without spaces/hyphens. Compact mode is useful for exports where codes are expected as `00123` instead of `00-123`.

- `PL` codes are normalized to `NN-NNN`, for example `00123` -> `00-123` and `1234` -> `01-234`.
- In compact mode, `PL` and `PT` separator-based codes are written without separators, for example `00-123` -> `00123` and `1000-123` -> `1000123`.
- Numeric European codes with missing leading zeros are padded to the required country length, for example German `4109` -> `04109`.
- Countries with standard separators are normalized, for example `11000` -> `110 00` for Czechia/Slovakia/Sweden/Greece and `1000123` -> `1000-123` for Portugal.
- Alphanumeric postal codes are uppercased and spaced where appropriate, for example `SW1A1AA` -> `SW1A 1AA` and `1012AB` -> `1012 AB`.

The app does not change country codes in the output. It only normalizes country-code aliases internally for validation logic.

Rows with `WARNING` can still be validated using the suggested postal-code fix. Rows with `ERROR` are blocked from API calls until corrected.

The pre-check issue table includes a country summary and filters. This helps find non-Polish postal-code issues in large files where many Polish rows may appear first.

Use **Download fixed input XLSX** to export a corrected input workbook. Use **Download fixed input CSV** only when CSV is required by your downstream process.

## Run Locally

1. Create virtualenv:

   ```bash
   python -m venv .venv
   ```

2. Activate virtualenv:

   Linux/macOS:

   ```bash
   source .venv/bin/activate
   ```

   Windows PowerShell may block activation scripts. You can skip activation and run commands through the venv Python directly.

3. Install dependencies:

   ```bash
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

4. Run the app:

   ```bash
   .venv\Scripts\python.exe -m streamlit run app.py
   ```

## Build EXE

On Windows:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m PyInstaller --onefile --name GeoapifyValidator --add-data "app.py;." --add-data "docs/change_shipping_locations.xml;docs" --collect-all streamlit launcher.py
```

The executable is created at:

```text
dist\GeoapifyValidator.exe
```

When launched, the exe starts local Streamlit on `http://localhost:8501`, opens the browser, and creates/uses `geoapify_cache.sqlite` next to the exe.

## Cache

The cache is stored in:

```text
geoapify_cache.sqlite
```

Version 2.0 uses a provider-aware cache table:

- `provider`
- `normalized_address`
- `original_address`
- `api_lat`
- `api_lon`
- `formatted_address`
- `confidence`
- `confidence_street_level`
- `confidence_building_level`
- `match_type`
- `raw_json`
- `processed_at`
- `error`

Existing v1 Geoapify cache rows are migrated automatically into the v2 table with provider `geoapify`.

## Sessions and Projects

Version 2.3 separates provider cache from validation sessions.

The provider cache is still shared and prevents repeated paid API calls for the same provider/address.

Validation results are stored per `Session ID`. This means you can validate multiple projects or multiple stages of the same project while keeping exports scoped to the chosen session.

In the sidebar:

1. Enter a project/session name.
2. Use the generated `Session ID` or click **Create new session**.
3. Run validation.
4. Download exports from the current session.

You can also load previous sessions from the sidebar and export their saved results later.

The **Previous sessions / projects** selector shows project name, Session ID, and last update time. Use **Use as active session** when you want to continue a saved session instead of only downloading its previous export.

## Local API Profiles

API keys are not saved automatically.

If you want the app to remember a key on your own computer:

1. Select a provider.
2. Enter the API key.
3. Enter a profile name.
4. Click **Save local API profile**.

Saved profiles are stored locally in `geoapify_cache.sqlite`. Use this only on a trusted machine because the key is stored in the local database.

## Validation Scope and Result Review

Version 2.5 adds a validation scope section. You can limit a run by:

- Excel row range,
- partial text search,
- pre-check status,
- cache status,
- maximum number of rows.

This is useful for demos and for checking a priority subset without processing the full file.

The results section includes colored status/distance cells and Google Maps links:

- original coordinate,
- API coordinate,
- comparison route between both points.

## Manual Data Editing

Use **Edit input data before pre-check** to manually fill or correct source data before validation.

This is useful when input rows have missing `Latitude` or `Longitude` values and you want to provide them manually before the Haversine comparison.

## XML Export

Version 2.1 can create:

```text
change_shipping_location_YYYYMMDD.xml
```

The XML is generated from the template:

```text
docs/change_shipping_locations.xml
```

Only the `Data` worksheet is regenerated. The `Info` and `Mapping` worksheets are preserved from the template.

The `Data` worksheet contains:

- `Type`: always `H`
- `Location ID`: from the mapped input data
- `Latitude`: API latitude rounded to 4 decimal places
- `Longitude`: API longitude rounded to 4 decimal places

All generated `Data` cells are written as text values in Excel XML format.

## Statuses

- `OK`: distance and match/confidence rules are satisfied.
- `CHECK`: distance or confidence should be reviewed.
- `BAD`: distance is above the configured CHECK threshold.
- `NO_MATCH`: provider returned no result.
- `ERROR`: API or input-data error.
- `SKIPPED_ALREADY_PROCESSED`: result was loaded from cache.

## Notes About Providers

Each provider has different response fields and licensing rules. Geoapify exposes confidence fields directly. Google, HERE, Mapbox, and Trimble return different quality signals, so the app maps them into a common result shape where possible.

For Trimble Maps / PC*MILER, confirm that the customer's license includes access to the required Trimble Maps REST Location APIs before production use.
