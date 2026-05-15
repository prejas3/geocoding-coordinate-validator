from __future__ import annotations

import io
import json
import math
import os
import re
import sqlite3
import sys
import time
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape

import pandas as pd
import requests
import streamlit as st


def get_base_dir() -> Path:
    env_base_dir = os.environ.get("GEOAPP_BASE_DIR")
    if env_base_dir:
        return Path(env_base_dir)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_resource_path(relative_path: str) -> Path:
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        return Path(bundle_dir) / relative_path
    return get_base_dir() / relative_path


CACHE_PATH = get_base_dir() / "geoapify_cache.sqlite"
XML_TEMPLATE_PATH = get_resource_path("docs/change_shipping_locations.xml")
GEOAPIFY_URL = "https://api.geoapify.com/v1/geocode/search"
GOOGLE_URL = "https://maps.googleapis.com/maps/api/geocode/json"
HERE_URL = "https://geocode.search.hereapi.com/v1/geocode"
MAPBOX_URL = "https://api.mapbox.com/geocoding/v5/mapbox.places/{query}.json"
TRIMBLE_URL = "https://pcmiler.alk.com/apis/rest/v1.0/service.svc/locations"

PROVIDERS = {
    "geoapify": "Geoapify",
    "google": "Google Geocoding",
    "here": "HERE Geocoding",
    "mapbox": "Mapbox Geocoding",
    "trimble": "Trimble Maps / PC*MILER",
}

PROVIDER_STATUS = {
    "geoapify": {"status": "available", "note": "Verified in this app"},
    "google": {"status": "not available now", "note": "Connector exists, but production behavior has not been verified"},
    "here": {"status": "not available now", "note": "Connector exists, but production behavior has not been verified"},
    "mapbox": {"status": "not available now", "note": "Connector exists, but production behavior has not been verified"},
    "trimble": {"status": "not available now", "note": "Requires customer PC*MILER / Trimble Maps API access and verification"},
}

POSTAL_FORMATS = {
    "standard": "Standard country format",
    "compact": "Compact / no separators",
}

RESULT_COLUMNS = [
    "API Provider",
    "API Latitude",
    "API Longitude",
    "API Address",
    "API Confidence",
    "API Street Confidence",
    "API Building Confidence",
    "API Match Type",
    "Distance Meters",
    "Validation Status",
    "Original Maps URL",
    "API Maps URL",
    "Compare Maps URL",
    "Processed At",
    "Precheck",
    "Error",
]

CANONICAL_FIELDS = {
    "location_id": {"label": "Location ID", "required": False},
    "street": {"label": "Street / Address", "required": True},
    "city": {"label": "City", "required": True},
    "postal_code": {"label": "Postal Code", "required": True},
    "country_code": {"label": "Country Code", "required": True},
    "latitude": {"label": "Latitude", "required": True},
    "longitude": {"label": "Longitude", "required": True},
}

FIELD_KEYWORDS = {
    "location_id": ["location id", "location_id", "loc id", "id", "site id", "customer id"],
    "street": ["street name", "street", "address", "address line", "road", "house"],
    "city": ["city name", "city", "town", "locality", "municipality"],
    "postal_code": ["postal code", "postcode", "post code", "zip code", "zipcode", "zip"],
    "country_code": ["country code", "country", "country iso", "iso country"],
    "latitude": ["latitude", "lat", "y"],
    "longitude": ["longitude", "lon", "lng", "long", "x"],
}

EUROPE_POSTAL_RULES = {
    "AL": {"name": "Albania", "pattern": r"^\d{4}$", "example": "1001"},
    "AD": {"name": "Andorra", "pattern": r"^AD\d{3}$", "example": "AD500"},
    "AT": {"name": "Austria", "pattern": r"^\d{4}$", "example": "1010"},
    "BA": {"name": "Bosnia and Herzegovina", "pattern": r"^\d{5}$", "example": "71000"},
    "BE": {"name": "Belgium", "pattern": r"^\d{4}$", "example": "1000"},
    "BG": {"name": "Bulgaria", "pattern": r"^\d{4}$", "example": "1000"},
    "BY": {"name": "Belarus", "pattern": r"^\d{6}$", "example": "220000"},
    "CH": {"name": "Switzerland", "pattern": r"^\d{4}$", "example": "8000"},
    "CY": {"name": "Cyprus", "pattern": r"^\d{4}$", "example": "1010"},
    "CZ": {"name": "Czechia", "pattern": r"^\d{3}\s?\d{2}$", "example": "11000"},
    "DE": {"name": "Germany", "pattern": r"^\d{5}$", "example": "10115"},
    "DK": {"name": "Denmark", "pattern": r"^\d{4}$", "example": "2100"},
    "EE": {"name": "Estonia", "pattern": r"^\d{5}$", "example": "10111"},
    "ES": {"name": "Spain", "pattern": r"^\d{5}$", "example": "28013"},
    "FI": {"name": "Finland", "pattern": r"^\d{5}$", "example": "00100"},
    "FO": {"name": "Faroe Islands", "pattern": r"^(FO-)?\d{3}$", "example": "FO-100"},
    "FR": {"name": "France", "pattern": r"^\d{5}$", "example": "75001"},
    "GB": {"name": "United Kingdom", "pattern": r"^[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}$", "example": "SW1A1AA"},
    "GL": {"name": "Greenland", "pattern": r"^\d{4}$", "example": "3900"},
    "GG": {"name": "Guernsey", "pattern": r"^GY\d{1,2}\s?\d[A-Z]{2}$", "example": "GY11AA"},
    "GI": {"name": "Gibraltar", "pattern": r"^GX11\s?1AA$", "example": "GX111AA"},
    "GR": {"name": "Greece", "pattern": r"^\d{3}\s?\d{2}$", "example": "10558"},
    "HR": {"name": "Croatia", "pattern": r"^\d{5}$", "example": "10000"},
    "HU": {"name": "Hungary", "pattern": r"^\d{4}$", "example": "1051"},
    "IE": {"name": "Ireland", "pattern": r"^[A-Z0-9]{3}\s?[A-Z0-9]{4}$", "example": "D02X285"},
    "IM": {"name": "Isle of Man", "pattern": r"^IM\d{1,2}\s?\d[A-Z]{2}$", "example": "IM11AA"},
    "IS": {"name": "Iceland", "pattern": r"^\d{3}$", "example": "101"},
    "IT": {"name": "Italy", "pattern": r"^\d{5}$", "example": "00118"},
    "JE": {"name": "Jersey", "pattern": r"^JE\d{1,2}\s?\d[A-Z]{2}$", "example": "JE11AA"},
    "LI": {"name": "Liechtenstein", "pattern": r"^\d{4}$", "example": "9490"},
    "LT": {"name": "Lithuania", "pattern": r"^(LT-)?\d{5}$", "example": "LT-01100"},
    "LU": {"name": "Luxembourg", "pattern": r"^(L-)?\d{4}$", "example": "L-1111"},
    "LV": {"name": "Latvia", "pattern": r"^(LV-)?\d{4}$", "example": "LV-1050"},
    "MC": {"name": "Monaco", "pattern": r"^980\d{2}$", "example": "98000"},
    "MD": {"name": "Moldova", "pattern": r"^(MD-)?\d{4}$", "example": "MD-2001"},
    "ME": {"name": "Montenegro", "pattern": r"^\d{5}$", "example": "81000"},
    "MK": {"name": "North Macedonia", "pattern": r"^\d{4}$", "example": "1000"},
    "MT": {"name": "Malta", "pattern": r"^[A-Z]{3}\s?\d{4}$", "example": "VLT1117"},
    "NL": {"name": "Netherlands", "pattern": r"^\d{4}\s?[A-Z]{2}$", "example": "1012AB"},
    "NO": {"name": "Norway", "pattern": r"^\d{4}$", "example": "0150"},
    "PL": {"name": "Poland", "pattern": r"^\d{2}-?\d{3}$", "example": "00-123"},
    "PT": {"name": "Portugal", "pattern": r"^\d{4}-?\d{3}$", "example": "1000-123"},
    "RO": {"name": "Romania", "pattern": r"^\d{6}$", "example": "010011"},
    "RS": {"name": "Serbia", "pattern": r"^\d{5}$", "example": "11000"},
    "RU": {"name": "Russia", "pattern": r"^\d{6}$", "example": "101000"},
    "SE": {"name": "Sweden", "pattern": r"^\d{3}\s?\d{2}$", "example": "11122"},
    "SI": {"name": "Slovenia", "pattern": r"^\d{4}$", "example": "1000"},
    "SK": {"name": "Slovakia", "pattern": r"^\d{3}\s?\d{2}$", "example": "81101"},
    "SM": {"name": "San Marino", "pattern": r"^4789\d$", "example": "47890"},
    "TR": {"name": "Turkey", "pattern": r"^\d{5}$", "example": "34000"},
    "UA": {"name": "Ukraine", "pattern": r"^\d{5}$", "example": "01001"},
    "US": {"name": "United States", "pattern": r"^\d{5}(-\d{4})?$", "example": "10001"},
    "VA": {"name": "Vatican City", "pattern": r"^00120$", "example": "00120"},
    "XK": {"name": "Kosovo", "pattern": r"^\d{5}$", "example": "10000"},
}

ISO3_TO_ISO2 = {
    "ALB": "AL",
    "AND": "AD",
    "AUT": "AT",
    "BEL": "BE",
    "BIH": "BA",
    "BGR": "BG",
    "HRV": "HR",
    "MNE": "ME",
    "CZE": "CZ",
    "DNK": "DK",
    "EST": "EE",
    "FIN": "FI",
    "FRA": "FR",
    "GRC": "GR",
    "ESP": "ES",
    "NLD": "NL",
    "IRL": "IE",
    "ISL": "IS",
    "XKX": "XK",
    "LIE": "LI",
    "LTU": "LT",
    "LUX": "LU",
    "LVA": "LV",
    "MKD": "MK",
    "MLT": "MT",
    "MDA": "MD",
    "MCO": "MC",
    "DEU": "DE",
    "NOR": "NO",
    "POL": "PL",
    "PRT": "PT",
    "ROU": "RO",
    "SMR": "SM",
    "SRB": "RS",
    "SVK": "SK",
    "SVN": "SI",
    "CHE": "CH",
    "SWE": "SE",
    "UKR": "UA",
    "VAT": "VA",
    "HUN": "HU",
    "GBR": "GB",
    "ITA": "IT",
    "GIB": "GI",
    "FRO": "FO",
    "GRL": "GL",
    "GGY": "GG",
    "JEY": "JE",
    "IMN": "IM",
    "TUR": "TR",
    "USA": "US",
}

COUNTRY_NAME_TO_ISO2 = {
    re.sub(r"[^A-Z]", "", rule["name"].upper()): code
    for code, rule in EUROPE_POSTAL_RULES.items()
}
COUNTRY_NAME_TO_ISO2.update(
    {
        "CZECHREPUBLIC": "CZ",
        "GREATBRITAIN": "GB",
        "UNITEDKINGDOM": "GB",
        "ENGLAND": "GB",
        "SCOTLAND": "GB",
        "WALES": "GB",
        "NORTHERNIRELAND": "GB",
        "GREECE": "GR",
        "POLAND": "PL",
        "POLSKA": "PL",
        "ROMANIA": "RO",
        "AUSTRIA": "AT",
        "UNITEDSTATES": "US",
        "UNITEDSTATESOFAMERICA": "US",
        "AMERICA": "US",
    }
)

OK_MATCH_TYPES = {
    "full_match",
    "match_by_building",
    "match_by_street",
    "rooftop",
    "range_interpolated",
    "street",
    "houseNumber",
    "address",
}

TRANSLATIONS = {
    "en": {
        "title": "Geocoding Coordinate Validator 2.5",
        "caption": "Validate coordinates from XLSX, CSV, or JSON with provider-aware cache.",
        "language": "Language",
        "provider": "Geocoding provider",
        "api_key": "API key / token",
        "upload": "Upload XLSX, CSV, or JSON",
        "preview": "Preview",
        "mapping": "Column mapping",
        "precheck": "Pre-check",
        "settings": "Validation settings",
        "start": "Start validation",
        "download": "Download Excel",
        "records": "Records",
        "cached": "Already in cache",
        "to_api": "Unique API calls",
        "credits": "Estimated credits",
        "invalid": "Pre-check issues",
        "warning_3000": "More than 3000 unique API calls are needed. Consider lowering the session limit and continuing later.",
        "need_key": "Enter an API key before calling the selected provider.",
        "done": "Validation finished for the available session scope.",
        "stopped": "Processing stopped. Current results and cache were preserved; you can continue later.",
        "file_help": "Upload a file to preview data and configure mapping.",
    },
    "pl": {
        "title": "Walidator Wspolrzednych 2.5",
        "caption": "Walidacja wspolrzednych z XLSX, CSV albo JSON z cache per provider API.",
        "language": "Jezyk",
        "provider": "Provider geocodingu",
        "api_key": "API key / token",
        "upload": "Wgraj XLSX, CSV albo JSON",
        "preview": "Podglad",
        "mapping": "Mapowanie kolumn",
        "precheck": "Walidacja wstepna",
        "settings": "Ustawienia walidacji",
        "start": "Start validation",
        "download": "Download Excel",
        "records": "Rekordy",
        "cached": "Juz w cache",
        "to_api": "Unikalne zapytania API",
        "credits": "Szacowane credits",
        "invalid": "Problemy pre-check",
        "warning_3000": "Do API trzeba wyslac ponad 3000 unikalnych zapytan. Zmniejsz limit sesji i kontynuuj pozniej.",
        "need_key": "Podaj API key przed odpytaniem wybranego providera.",
        "done": "Walidacja zakonczona dla dostepnego zakresu tej sesji.",
        "stopped": "Przetwarzanie zatrzymane. Zachowano wyniki i cache; mozesz kontynuowac pozniej.",
        "file_help": "Wgraj plik, aby zobaczyc dane i skonfigurowac mapowanie.",
    },
}


@dataclass
class ValidationRules:
    ok_distance_m: float
    check_distance_m: float
    min_ok_confidence: float
    medium_confidence_min: float
    medium_confidence_max: float
    ok_match_types: set[str]


@dataclass
class GeocodeResult:
    api_lat: float | None = None
    api_lon: float | None = None
    formatted_address: str | None = None
    confidence: float | None = None
    confidence_street_level: float | None = None
    confidence_building_level: float | None = None
    match_type: str | None = None
    raw_json: dict[str, Any] | list[Any] | None = None
    processed_at: str | None = None
    error: str | None = None
    from_cache: bool = False
    no_match: bool = False


def tr(lang: str, key: str) -> str:
    return TRANSLATIONS.get(lang, TRANSLATIONS["en"]).get(key, TRANSLATIONS["en"].get(key, key))


def provider_label(provider: str) -> str:
    status = PROVIDER_STATUS.get(provider, {}).get("status", "not available now")
    return f"{PROVIDERS.get(provider, provider)} - {status}"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_address(address: str) -> str:
    return re.sub(r"\s+", " ", str(address).strip().lower())


def normalize_col_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(name).strip().lower()).strip()


def as_text(value: Any) -> str:
    if pd.isna(value):
        return ""
    text = str(value).strip()
    if text.endswith(".0") and re.fullmatch(r"\d+\.0", text):
        return text[:-2]
    return text


def as_float(value: Any) -> float | None:
    if pd.isna(value):
        return None
    try:
        return float(str(value).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None


def google_maps_point_url(lat: float | None, lon: float | None) -> str:
    if lat is None or lon is None:
        return ""
    return f"https://www.google.com/maps/search/?api=1&query={lat:.7f},{lon:.7f}"


def google_maps_compare_url(
    original_lat: float | None,
    original_lon: float | None,
    api_lat: float | None,
    api_lon: float | None,
) -> str:
    if original_lat is None or original_lon is None or api_lat is None or api_lon is None:
        return ""
    return f"https://www.google.com/maps/dir/{original_lat:.7f},{original_lon:.7f}/{api_lat:.7f},{api_lon:.7f}"


def format_distance(value: Any) -> str:
    distance = as_float(value)
    if distance is None:
        return ""
    if abs(distance) >= 1000:
        return f"{distance / 1000:,.1f} km"
    return f"{distance:,.1f} m"


def filter_dataframe_text(df: pd.DataFrame, query: str, columns: list[str] | None = None) -> pd.DataFrame:
    query = query.strip().lower()
    if not query or df.empty:
        return df
    search_columns = [column for column in (columns or list(df.columns)) if column in df.columns]
    if not search_columns:
        return df
    text = df[search_columns].fillna("").astype(str).agg(" ".join, axis=1).str.lower()
    return df[text.str.contains(re.escape(query), na=False)]


def result_display_dataframe(result_df: pd.DataFrame) -> pd.DataFrame:
    display_df = result_df.copy()
    if "Distance Meters" in display_df.columns:
        display_df["Distance"] = display_df["Distance Meters"].apply(format_distance)
    if "Original Maps URL" in display_df.columns:
        display_df["Original map"] = display_df["Original Maps URL"]
    if "API Maps URL" in display_df.columns:
        display_df["API map"] = display_df["API Maps URL"]
    if "Compare Maps URL" in display_df.columns:
        display_df["Compare"] = display_df["Compare Maps URL"]
    priority_columns = [
        "Validation Status",
        "Distance",
        "Location ID",
        "API Provider",
        "Compare",
        "Original map",
        "API map",
        "Latitude",
        "Longitude",
        "API Latitude",
        "API Longitude",
        "API Address",
        "API Confidence",
        "API Match Type",
        "Precheck",
        "Error",
    ]
    hidden_helper_columns = {"Distance Meters", "Compare Maps URL", "Original Maps URL", "API Maps URL"}
    ordered = [column for column in priority_columns if column in display_df.columns]
    ordered.extend([column for column in display_df.columns if column not in ordered and column not in hidden_helper_columns])
    return display_df[ordered]


def style_result_rows(df: pd.DataFrame) -> pd.io.formats.style.Styler:
    status_colors = {
        "OK": "background-color: #166534; color: #ffffff; font-weight: 700",
        "CHECK": "background-color: #a16207; color: #ffffff; font-weight: 700",
        "BAD": "background-color: #991b1b; color: #ffffff; font-weight: 700",
        "ERROR": "background-color: #7f1d1d; color: #ffffff; font-weight: 700",
        "NO_MATCH": "background-color: #4c1d95; color: #ffffff; font-weight: 700",
        "SKIPPED_ALREADY_PROCESSED": "background-color: #1d4ed8; color: #ffffff; font-weight: 700",
    }

    def style_cell(value: Any) -> str:
        return status_colors.get(as_text(value), "")

    styler = df.style
    if "Validation Status" in df.columns:
        styler = styler.map(style_cell, subset=["Validation Status"])
    if "Distance" in df.columns:
        def distance_style(value: Any) -> str:
            text = as_text(value).replace(",", "")
            if text.endswith(" km"):
                distance = as_float(text.replace(" km", "")) * 1000 if as_float(text.replace(" km", "")) is not None else None
            else:
                distance = as_float(text.replace(" m", ""))
            if distance is None:
                return ""
            if distance <= 50:
                return "background-color: #14532d; color: #ffffff; font-weight: 700"
            if distance <= 250:
                return "background-color: #854d0e; color: #ffffff; font-weight: 700"
            return "background-color: #991b1b; color: #ffffff; font-weight: 700"

        styler = styler.map(distance_style, subset=["Distance"])
    return styler


def result_summary(result_df: pd.DataFrame) -> dict[str, int]:
    if "Validation Status" not in result_df.columns:
        return {}
    counts = result_df["Validation Status"].fillna("").astype(str).value_counts().to_dict()
    return {status: int(counts.get(status, 0)) for status in ["OK", "CHECK", "BAD", "ERROR", "NO_MATCH", "SKIPPED_ALREADY_PROCESSED"]}


def normalize_country(value: Any) -> str:
    country = as_text(value).upper()
    country = re.sub(r"[^A-Z]", "", country)
    if country in ISO3_TO_ISO2:
        return ISO3_TO_ISO2[country]
    if country in COUNTRY_NAME_TO_ISO2:
        return COUNTRY_NAME_TO_ISO2[country]
    if country in {"PL", "POL", "POLAND", "POLSKA"}:
        return "PL"
    if country in {"UK", "UNITEDKINGDOM", "GREATBRITAIN"}:
        return "GB"
    if country in {"EL", "GREECE"}:
        return "GR"
    return country


def compact_postal_code(value: Any) -> str:
    return re.sub(r"[\s-]+", "", as_text(value).strip().upper())


def normalize_polish_postal_code(value: Any) -> str:
    code = as_text(value)
    digits = re.sub(r"\D", "", code)
    if len(digits) == 5:
        return f"{digits[:2]}-{digits[2:]}"
    return compact_postal_code(code)


def normalize_postal_code_for_country(country: str, postal_code: Any) -> str:
    code = as_text(postal_code).strip().upper()
    compact = compact_postal_code(code)
    digits = re.sub(r"\D", "", compact)
    if country == "PL" and 1 <= len(digits) <= 5:
        padded = digits.zfill(5)
        return f"{padded[:2]}-{padded[2:]}"
    rule = EUROPE_POSTAL_RULES.get(country)
    if rule:
        numeric_length_match = re.fullmatch(r"\^\\d\{(\d+)\}\$", rule["pattern"])
        if numeric_length_match and digits and len(digits) < int(numeric_length_match.group(1)):
            return digits.zfill(int(numeric_length_match.group(1)))
    if country == "PT" and len(digits) == 7:
        return f"{digits[:4]}-{digits[4:]}"
    if country in {"CZ", "GR", "SK", "SE"} and len(digits) == 5:
        return f"{digits[:3]} {digits[3:]}"
    if country == "NL" and re.fullmatch(r"\d{4}[A-Z]{2}", compact):
        return f"{compact[:4]} {compact[4:]}"
    if country == "MT" and re.fullmatch(r"[A-Z]{3}\d{4}", compact):
        return f"{compact[:3]} {compact[3:]}"
    if country == "IE" and re.fullmatch(r"[A-Z0-9]{7}", compact):
        return f"{compact[:3]} {compact[3:]}"
    if country == "GB" and len(compact) > 3 and re.search(r"\d[A-Z]{2}$", compact):
        return f"{compact[:-3]} {compact[-3:]}"
    if country == "US" and len(digits) == 9:
        return f"{digits[:5]}-{digits[5:]}"
    for prefix_country, prefix in {"LT": "LT", "LV": "LV", "MD": "MD", "LU": "L", "FO": "FO"}.items():
        if country == prefix_country:
            size = 3 if country == "FO" else 4 if country in {"LV", "MD", "LU"} else 5
            if re.fullmatch(rf"{prefix}{digits}", compact) and len(digits) == size:
                return f"{prefix}-{digits}"
    return compact


def format_postal_code(country: str, postal_code: Any, postal_format: str) -> str:
    normalized = normalize_postal_code_for_country(country, postal_code)
    if postal_format == "compact":
        return compact_postal_code(normalized)
    return normalized


def suggested_postal_code_fix(country: str, postal_code: Any) -> str | None:
    code = as_text(postal_code)
    normalized = normalize_postal_code_for_country(country, code)
    if normalized and normalized != code.strip().upper():
        severity, _message = validate_postal_code(country, normalized, allow_suggestions=False)
        if severity is None:
            return normalized
    rule = EUROPE_POSTAL_RULES.get(country)
    if rule and normalized and re.fullmatch(rule["pattern"], normalized):
        return normalized if normalized != code else None
    return None


def validate_postal_code(
    country: str,
    postal_code: Any,
    allow_suggestions: bool = True,
) -> tuple[str | None, str | None]:
    code = as_text(postal_code)
    candidate = code.strip().upper()
    rule = EUROPE_POSTAL_RULES.get(country)
    if not rule:
        return None, None
    if re.fullmatch(rule["pattern"], candidate):
        return None, None
    if allow_suggestions and suggested_postal_code_fix(country, code):
        return "WARNING", f"{rule['name']} postal code can be normalized to standard format {rule['example']}"
    return "ERROR", f"{rule['name']} postal code should match format like {rule['example']}"


def load_input_file(uploaded_file: Any) -> pd.DataFrame:
    name = uploaded_file.name.lower()
    if name.endswith((".xlsx", ".xlsm", ".xls")):
        return pd.read_excel(uploaded_file, dtype=str)
    if name.endswith(".csv"):
        try:
            return pd.read_csv(uploaded_file, dtype=str, sep=None, engine="python", encoding="utf-8-sig")
        except UnicodeDecodeError:
            uploaded_file.seek(0)
            return pd.read_csv(uploaded_file, dtype=str, sep=None, engine="python", encoding="latin1")
    if name.endswith(".json"):
        payload = json.load(uploaded_file)
        if isinstance(payload, list):
            return pd.json_normalize(payload).astype("string")
        if isinstance(payload, dict):
            list_keys = [key for key, value in payload.items() if isinstance(value, list)]
            if list_keys:
                return pd.json_normalize(payload[list_keys[0]]).astype("string")
            return pd.json_normalize(payload).astype("string")
        raise ValueError("Unsupported JSON structure")
    raise ValueError("Unsupported file type")


def guess_column_mapping(df: pd.DataFrame) -> dict[str, str | None]:
    mapping: dict[str, str | None] = {}
    normalized_columns = {column: normalize_col_name(column) for column in df.columns}
    for field, keywords in FIELD_KEYWORDS.items():
        best_column = None
        best_score = 0
        for column, normalized in normalized_columns.items():
            score = 0
            for keyword in keywords:
                normalized_keyword = normalize_col_name(keyword)
                if normalized == normalized_keyword:
                    score = max(score, 100)
                elif normalized_keyword in normalized:
                    score = max(score, 70)
                elif all(part in normalized for part in normalized_keyword.split()):
                    score = max(score, 50)
            if score > best_score:
                best_score = score
                best_column = column
        mapping[field] = best_column if best_score else None
    return mapping


def mapped_value(row: pd.Series, mapping: dict[str, str | None], field: str) -> str:
    column = mapping.get(field)
    if not column:
        return ""
    return as_text(row.get(column))


def build_address(row: pd.Series, mapping: dict[str, str | None]) -> str:
    street = mapped_value(row, mapping, "street")
    postal_code = mapped_value(row, mapping, "postal_code")
    city = mapped_value(row, mapping, "city")
    country = mapped_value(row, mapping, "country_code")
    return normalize_address(f"{street}, {postal_code} {city}, {country}")


def address_display(row: pd.Series, mapping: dict[str, str | None], postal_format: str = "standard") -> str:
    street = mapped_value(row, mapping, "street")
    postal_code = mapped_value(row, mapping, "postal_code")
    city = mapped_value(row, mapping, "city")
    country = mapped_value(row, mapping, "country_code")
    normalized_country = normalize_country(country)
    postal_code = format_postal_code(normalized_country, postal_code, postal_format)
    return re.sub(r"\s+", " ", f"{street}, {postal_code} {city}, {country}").strip()


def fixed_address_display(row: pd.Series, mapping: dict[str, str | None], postal_format: str = "standard") -> str:
    street = mapped_value(row, mapping, "street")
    country = normalize_country(mapped_value(row, mapping, "country_code"))
    postal_code = fixed_postal_code_value(row, mapping, postal_format) or format_postal_code(country, mapped_value(row, mapping, "postal_code"), postal_format)
    city = mapped_value(row, mapping, "city")
    country = mapped_value(row, mapping, "country_code")
    return re.sub(r"\s+", " ", f"{street}, {postal_code} {city}, {country}").strip()


def cache_address_for_validation(row: pd.Series, mapping: dict[str, str | None], postal_format: str = "standard") -> str:
    street = mapped_value(row, mapping, "street")
    country = normalize_country(mapped_value(row, mapping, "country_code"))
    postal_code = fixed_postal_code_value(row, mapping, postal_format) or format_postal_code(country, mapped_value(row, mapping, "postal_code"), postal_format)
    city = mapped_value(row, mapping, "city")
    country = mapped_value(row, mapping, "country_code")
    return normalize_address(f"{street}, {postal_code} {city}, {country}")


def fixed_postal_code_value(row: pd.Series, mapping: dict[str, str | None], postal_format: str = "standard") -> str | None:
    country = normalize_country(mapped_value(row, mapping, "country_code"))
    postal_code = mapped_value(row, mapping, "postal_code")
    suggested = suggested_postal_code_fix(country, postal_code)
    if suggested:
        return format_postal_code(country, suggested, postal_format)
    formatted = format_postal_code(country, postal_code, postal_format)
    original = as_text(postal_code).strip().upper()
    if formatted and formatted != original:
        return formatted
    return None


def apply_safe_postal_fixes(df: pd.DataFrame, mapping: dict[str, str | None], postal_format: str = "standard") -> pd.DataFrame:
    fixed_df = df.copy()
    postal_column = mapping.get("postal_code")
    if not postal_column:
        return fixed_df
    for index, row in fixed_df.iterrows():
        fix = fixed_postal_code_value(row, mapping, postal_format)
        if fix:
            fixed_df.at[index, postal_column] = fix
    return fixed_df


def precheck_row(row: pd.Series, mapping: dict[str, str | None], postal_format: str = "standard") -> tuple[str | None, str | None, str | None]:
    messages: list[str] = []
    severity: str | None = None

    def add_issue(issue_severity: str, message: str) -> None:
        nonlocal severity
        messages.append(message)
        if issue_severity == "ERROR" or severity is None:
            severity = issue_severity
        elif issue_severity == "WARNING" and severity != "ERROR":
            severity = "WARNING"

    missing_fields = [
        config["label"]
        for field, config in CANONICAL_FIELDS.items()
        if config["required"] and not mapped_value(row, mapping, field)
    ]
    if missing_fields:
        add_issue("ERROR", f"Missing data: {', '.join(missing_fields)}")

    lat_text = mapped_value(row, mapping, "latitude")
    lon_text = mapped_value(row, mapping, "longitude")
    lat = as_float(lat_text)
    lon = as_float(lon_text)
    if not lat_text or not lon_text:
        missing_coords = []
        if not lat_text:
            missing_coords.append("Latitude")
        if not lon_text:
            missing_coords.append("Longitude")
        add_issue("ERROR", f"Missing coordinates: {', '.join(missing_coords)}")
    elif lat is None or lon is None:
        add_issue("ERROR", "Invalid coordinate number format")
    else:
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            add_issue("ERROR", "Coordinates out of range")
        if lat == 0 or lon == 0:
            zero_coords = []
            if lat == 0:
                zero_coords.append("Latitude")
            if lon == 0:
                zero_coords.append("Longitude")
            add_issue("ERROR", f"Coordinates contain zero placeholder: {', '.join(zero_coords)}")

    country = normalize_country(mapped_value(row, mapping, "country_code"))
    postal_code = mapped_value(row, mapping, "postal_code")
    postal_severity, postal_message = validate_postal_code(country, postal_code)
    postal_fix = suggested_postal_code_fix(country, postal_code)
    if postal_fix:
        postal_fix = format_postal_code(country, postal_fix, postal_format)
        if postal_fix == as_text(postal_code).strip().upper():
            postal_fix = None
    if postal_severity:
        if postal_fix:
            add_issue("WARNING", postal_message or "Postal code can be normalized before validation")
        else:
            add_issue(postal_severity, postal_message or "Postal code format issue")
    if postal_fix and not postal_severity:
        add_issue("WARNING", "Postal code can be normalized before validation")
    return severity, "; ".join(messages) if messages else None, postal_fix


def build_precheck(df: pd.DataFrame, mapping: dict[str, str | None], postal_format: str = "standard") -> pd.DataFrame:
    rows = []
    for index, row in df.iterrows():
        severity, message, suggested_fix = precheck_row(row, mapping, postal_format)
        rows.append(
            {
                "Row": index + 2,
                "Severity": severity or "OK",
                "Message": message or "",
                "Country Code": mapped_value(row, mapping, "country_code"),
                "Normalized Country": normalize_country(mapped_value(row, mapping, "country_code")),
                "Postal Code": mapped_value(row, mapping, "postal_code"),
                "Suggested Postal Code": suggested_fix or "",
                "Address": address_display(row, mapping, postal_format) if severity is None else "",
                "Fixed Address": fixed_address_display(row, mapping, postal_format) if suggested_fix else "",
            }
        )
    result = pd.DataFrame(rows)
    result.index = df.index
    return result


def init_cache() -> None:
    with sqlite3.connect(CACHE_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS geocode_cache_v2 (
                provider TEXT NOT NULL,
                normalized_address TEXT NOT NULL,
                original_address TEXT NOT NULL,
                api_lat REAL,
                api_lon REAL,
                formatted_address TEXT,
                confidence REAL,
                confidence_street_level REAL,
                confidence_building_level REAL,
                match_type TEXT,
                raw_json TEXT,
                processed_at TEXT NOT NULL,
                error TEXT,
                PRIMARY KEY (provider, normalized_address)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS validation_sessions (
                session_id TEXT PRIMARY KEY,
                project_name TEXT NOT NULL,
                provider TEXT NOT NULL,
                source_file TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS validation_session_rows (
                session_id TEXT NOT NULL,
                row_number INTEGER NOT NULL,
                row_json TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (session_id, row_number),
                FOREIGN KEY (session_id) REFERENCES validation_sessions(session_id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS api_profiles (
                provider TEXT NOT NULL,
                profile_name TEXT NOT NULL,
                api_key TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (provider, profile_name)
            )
            """
        )
        old_exists = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='geocode_cache'"
        ).fetchone()
        if old_exists:
            conn.execute(
                """
                INSERT OR IGNORE INTO geocode_cache_v2 (
                    provider,
                    normalized_address,
                    original_address,
                    api_lat,
                    api_lon,
                    formatted_address,
                    confidence,
                    confidence_street_level,
                    confidence_building_level,
                    match_type,
                    raw_json,
                    processed_at,
                    error
                )
                SELECT
                    'geoapify',
                    normalized_address,
                    original_address,
                    api_lat,
                    api_lon,
                    formatted_address,
                    confidence,
                    confidence_street_level,
                    confidence_building_level,
                    match_type,
                    raw_json,
                    processed_at,
                    error
                FROM geocode_cache
                """
            )
        conn.commit()


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower())
    return slug.strip("-") or "project"


def new_session_id(project_name: str) -> str:
    return f"{slugify(project_name)}-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"


def upsert_validation_session(session_id: str, project_name: str, provider: str, source_file: str | None) -> None:
    now = utc_now_iso()
    with sqlite3.connect(CACHE_PATH) as conn:
        conn.execute(
            """
            INSERT INTO validation_sessions (session_id, project_name, provider, source_file, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                project_name = excluded.project_name,
                provider = excluded.provider,
                source_file = excluded.source_file,
                updated_at = excluded.updated_at
            """,
            (session_id, project_name, provider, source_file, now, now),
        )
        conn.commit()


def save_validation_session_row(session_id: str, row_number: int, row_data: dict[str, Any]) -> None:
    safe_row = {
        key: (None if pd.isna(value) else value)
        for key, value in row_data.items()
    }
    with sqlite3.connect(CACHE_PATH) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO validation_session_rows (session_id, row_number, row_json, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (session_id, row_number, json.dumps(safe_row, ensure_ascii=False), utc_now_iso()),
        )
        conn.commit()


def list_validation_sessions() -> list[dict[str, Any]]:
    with sqlite3.connect(CACHE_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT session_id, project_name, provider, source_file, created_at, updated_at
            FROM validation_sessions
            ORDER BY updated_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def load_validation_session_results(session_id: str) -> pd.DataFrame:
    with sqlite3.connect(CACHE_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT row_json
            FROM validation_session_rows
            WHERE session_id = ?
            ORDER BY row_number
            """,
            (session_id,),
        ).fetchall()
    return pd.DataFrame([json.loads(row["row_json"]) for row in rows])


def list_api_profiles(provider: str) -> list[dict[str, Any]]:
    with sqlite3.connect(CACHE_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT provider, profile_name, updated_at
            FROM api_profiles
            WHERE provider = ?
            ORDER BY profile_name
            """,
            (provider,),
        ).fetchall()
    return [dict(row) for row in rows]


def load_api_profile_key(provider: str, profile_name: str) -> str:
    with sqlite3.connect(CACHE_PATH) as conn:
        row = conn.execute(
            """
            SELECT api_key
            FROM api_profiles
            WHERE provider = ? AND profile_name = ?
            """,
            (provider, profile_name),
        ).fetchone()
    return row[0] if row else ""


def save_api_profile(provider: str, profile_name: str, api_key: str) -> None:
    with sqlite3.connect(CACHE_PATH) as conn:
        conn.execute(
            """
            INSERT INTO api_profiles (provider, profile_name, api_key, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(provider, profile_name) DO UPDATE SET
                api_key = excluded.api_key,
                updated_at = excluded.updated_at
            """,
            (provider, profile_name.strip(), api_key, utc_now_iso()),
        )
        conn.commit()


def row_to_geocode_result(row: sqlite3.Row) -> GeocodeResult:
    raw_json = None
    if row["raw_json"]:
        try:
            raw_json = json.loads(row["raw_json"])
        except json.JSONDecodeError:
            raw_json = None
    return GeocodeResult(
        api_lat=row["api_lat"],
        api_lon=row["api_lon"],
        formatted_address=row["formatted_address"],
        confidence=row["confidence"],
        confidence_street_level=row["confidence_street_level"],
        confidence_building_level=row["confidence_building_level"],
        match_type=row["match_type"],
        raw_json=raw_json,
        processed_at=row["processed_at"],
        error=row["error"],
        from_cache=True,
        no_match=row["api_lat"] is None or row["api_lon"] is None,
    )


def get_cached_results(provider: str, normalized_addresses: list[str]) -> dict[str, GeocodeResult]:
    unique_addresses = sorted(set(normalized_addresses))
    if not unique_addresses:
        return {}
    results: dict[str, GeocodeResult] = {}
    with sqlite3.connect(CACHE_PATH) as conn:
        conn.row_factory = sqlite3.Row
        for start in range(0, len(unique_addresses), 500):
            chunk = unique_addresses[start : start + 500]
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(
                f"""
                SELECT * FROM geocode_cache_v2
                WHERE provider = ? AND normalized_address IN ({placeholders})
                """,
                [provider, *chunk],
            ).fetchall()
            for row in rows:
                results[row["normalized_address"]] = row_to_geocode_result(row)
    return results


def save_cache_result(provider: str, normalized_address: str, original_address: str, result: GeocodeResult) -> None:
    with sqlite3.connect(CACHE_PATH) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO geocode_cache_v2 (
                provider,
                normalized_address,
                original_address,
                api_lat,
                api_lon,
                formatted_address,
                confidence,
                confidence_street_level,
                confidence_building_level,
                match_type,
                raw_json,
                processed_at,
                error
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                provider,
                normalized_address,
                original_address,
                result.api_lat,
                result.api_lon,
                result.formatted_address,
                result.confidence,
                result.confidence_street_level,
                result.confidence_building_level,
                result.match_type,
                json.dumps(result.raw_json, ensure_ascii=False) if result.raw_json else None,
                result.processed_at or utc_now_iso(),
                result.error,
            ),
        )
        conn.commit()


def should_cache_result(result: GeocodeResult) -> bool:
    return result.error is None


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_radius_m = 6_371_000
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    return earth_radius_m * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def call_geoapify(address: str, api_key: str, session: requests.Session, timeout_seconds: int) -> GeocodeResult:
    processed_at = utc_now_iso()
    try:
        response = session.get(
            GEOAPIFY_URL,
            params={"text": address, "apiKey": api_key, "limit": 1, "format": "json"},
            timeout=timeout_seconds,
        )
    except requests.Timeout:
        return GeocodeResult(processed_at=processed_at, error="Geoapify request timed out")
    except requests.RequestException as exc:
        return GeocodeResult(processed_at=processed_at, error=f"Geoapify request failed: {exc}")

    if response.status_code in (401, 403):
        return GeocodeResult(processed_at=processed_at, error="Invalid Geoapify API key")
    if response.status_code == 429:
        return GeocodeResult(processed_at=processed_at, error="Geoapify rate or daily limit exceeded")
    if not response.ok:
        return GeocodeResult(processed_at=processed_at, error=f"Geoapify HTTP {response.status_code}")

    payload = response.json()
    results = payload.get("results") or []
    if not results:
        return GeocodeResult(raw_json=payload, processed_at=processed_at, no_match=True)
    item = results[0]
    rank = item.get("rank") or {}
    return GeocodeResult(
        api_lat=as_float(item.get("lat")),
        api_lon=as_float(item.get("lon")),
        formatted_address=item.get("formatted"),
        confidence=as_float(rank.get("confidence")),
        confidence_street_level=as_float(rank.get("confidence_street_level")),
        confidence_building_level=as_float(rank.get("confidence_building_level")),
        match_type=rank.get("match_type"),
        raw_json=payload,
        processed_at=processed_at,
    )


def call_google(address: str, api_key: str, session: requests.Session, timeout_seconds: int) -> GeocodeResult:
    processed_at = utc_now_iso()
    try:
        response = session.get(GOOGLE_URL, params={"address": address, "key": api_key}, timeout=timeout_seconds)
    except requests.Timeout:
        return GeocodeResult(processed_at=processed_at, error="Google request timed out")
    except requests.RequestException as exc:
        return GeocodeResult(processed_at=processed_at, error=f"Google request failed: {exc}")
    if response.status_code == 429:
        return GeocodeResult(processed_at=processed_at, error="Google rate or daily limit exceeded")
    if not response.ok:
        return GeocodeResult(processed_at=processed_at, error=f"Google HTTP {response.status_code}")

    payload = response.json()
    status = payload.get("status")
    if status == "ZERO_RESULTS":
        return GeocodeResult(raw_json=payload, processed_at=processed_at, no_match=True)
    if status in {"OVER_QUERY_LIMIT", "REQUEST_DENIED", "INVALID_REQUEST"}:
        return GeocodeResult(raw_json=payload, processed_at=processed_at, error=f"Google {status}")
    results = payload.get("results") or []
    if not results:
        return GeocodeResult(raw_json=payload, processed_at=processed_at, no_match=True)
    item = results[0]
    location = (item.get("geometry") or {}).get("location") or {}
    location_type = (item.get("geometry") or {}).get("location_type")
    match_type = "partial_match" if item.get("partial_match") else location_type
    return GeocodeResult(
        api_lat=as_float(location.get("lat")),
        api_lon=as_float(location.get("lng")),
        formatted_address=item.get("formatted_address"),
        match_type=match_type,
        raw_json=payload,
        processed_at=processed_at,
    )


def call_here(address: str, api_key: str, session: requests.Session, timeout_seconds: int) -> GeocodeResult:
    processed_at = utc_now_iso()
    try:
        response = session.get(HERE_URL, params={"q": address, "apiKey": api_key, "limit": 1}, timeout=timeout_seconds)
    except requests.Timeout:
        return GeocodeResult(processed_at=processed_at, error="HERE request timed out")
    except requests.RequestException as exc:
        return GeocodeResult(processed_at=processed_at, error=f"HERE request failed: {exc}")
    if response.status_code in (401, 403):
        return GeocodeResult(processed_at=processed_at, error="Invalid HERE API key")
    if response.status_code == 429:
        return GeocodeResult(processed_at=processed_at, error="HERE rate or daily limit exceeded")
    if not response.ok:
        return GeocodeResult(processed_at=processed_at, error=f"HERE HTTP {response.status_code}")

    payload = response.json()
    items = payload.get("items") or []
    if not items:
        return GeocodeResult(raw_json=payload, processed_at=processed_at, no_match=True)
    item = items[0]
    position = item.get("position") or {}
    scoring = item.get("scoring") or {}
    return GeocodeResult(
        api_lat=as_float(position.get("lat")),
        api_lon=as_float(position.get("lng")),
        formatted_address=(item.get("address") or {}).get("label") or item.get("title"),
        confidence=as_float(scoring.get("queryScore")),
        match_type=item.get("resultType"),
        raw_json=payload,
        processed_at=processed_at,
    )


def call_mapbox(address: str, api_key: str, session: requests.Session, timeout_seconds: int) -> GeocodeResult:
    processed_at = utc_now_iso()
    try:
        response = session.get(
            MAPBOX_URL.format(query=quote(address)),
            params={"access_token": api_key, "limit": 1},
            timeout=timeout_seconds,
        )
    except requests.Timeout:
        return GeocodeResult(processed_at=processed_at, error="Mapbox request timed out")
    except requests.RequestException as exc:
        return GeocodeResult(processed_at=processed_at, error=f"Mapbox request failed: {exc}")
    if response.status_code in (401, 403):
        return GeocodeResult(processed_at=processed_at, error="Invalid Mapbox access token")
    if response.status_code == 429:
        return GeocodeResult(processed_at=processed_at, error="Mapbox rate or daily limit exceeded")
    if not response.ok:
        return GeocodeResult(processed_at=processed_at, error=f"Mapbox HTTP {response.status_code}")

    payload = response.json()
    features = payload.get("features") or []
    if not features:
        return GeocodeResult(raw_json=payload, processed_at=processed_at, no_match=True)
    item = features[0]
    coords = item.get("center") or [None, None]
    place_types = item.get("place_type") or []
    return GeocodeResult(
        api_lat=as_float(coords[1]),
        api_lon=as_float(coords[0]),
        formatted_address=item.get("place_name"),
        confidence=as_float(item.get("relevance")),
        match_type=place_types[0] if place_types else None,
        raw_json=payload,
        processed_at=processed_at,
    )


def call_trimble(
    row: pd.Series,
    mapping: dict[str, str | None],
    api_key: str,
    session: requests.Session,
    timeout_seconds: int,
) -> GeocodeResult:
    processed_at = utc_now_iso()
    params = {
        "authToken": api_key,
        "street": mapped_value(row, mapping, "street"),
        "city": mapped_value(row, mapping, "city"),
        "postcode": mapped_value(row, mapping, "postal_code"),
        "region": normalize_country(mapped_value(row, mapping, "country_code")),
    }
    try:
        response = session.get(TRIMBLE_URL, params=params, timeout=timeout_seconds)
    except requests.Timeout:
        return GeocodeResult(processed_at=processed_at, error="Trimble request timed out")
    except requests.RequestException as exc:
        return GeocodeResult(processed_at=processed_at, error=f"Trimble request failed: {exc}")
    if response.status_code in (401, 403):
        return GeocodeResult(processed_at=processed_at, error="Invalid Trimble token or missing license")
    if response.status_code == 429:
        return GeocodeResult(processed_at=processed_at, error="Trimble rate or daily limit exceeded")
    if not response.ok:
        return GeocodeResult(processed_at=processed_at, error=f"Trimble HTTP {response.status_code}")

    payload = response.json()
    items = payload if isinstance(payload, list) else payload.get("Locations") or payload.get("locations") or []
    if not items:
        return GeocodeResult(raw_json=payload, processed_at=processed_at, no_match=True)
    item = items[0]
    coords = item.get("Coords") or item.get("coords") or item.get("Coordinates") or {}
    address = item.get("Address") or item.get("address") or item.get("Label") or item.get("label")
    return GeocodeResult(
        api_lat=as_float(coords.get("Lat") or coords.get("lat") or item.get("Lat") or item.get("lat")),
        api_lon=as_float(coords.get("Lon") or coords.get("lon") or coords.get("Lng") or item.get("Lon") or item.get("lon")),
        formatted_address=address if isinstance(address, str) else json.dumps(address, ensure_ascii=False),
        match_type=as_text(item.get("GeocodeQuality") or item.get("Confidence") or item.get("confidence")),
        raw_json=payload,
        processed_at=processed_at,
    )


def call_provider(
    provider: str,
    row: pd.Series,
    mapping: dict[str, str | None],
    address: str,
    api_key: str,
    session: requests.Session,
    timeout_seconds: int,
) -> GeocodeResult:
    try:
        if provider == "geoapify":
            return call_geoapify(address, api_key, session, timeout_seconds)
        if provider == "google":
            return call_google(address, api_key, session, timeout_seconds)
        if provider == "here":
            return call_here(address, api_key, session, timeout_seconds)
        if provider == "mapbox":
            return call_mapbox(address, api_key, session, timeout_seconds)
        if provider == "trimble":
            return call_trimble(row, mapping, api_key, session, timeout_seconds)
        return GeocodeResult(processed_at=utc_now_iso(), error="Unsupported provider")
    except ValueError:
        return GeocodeResult(processed_at=utc_now_iso(), error=f"{PROVIDERS[provider]} returned invalid JSON")


def determine_status(result: GeocodeResult, distance_meters: float | None, rules: ValidationRules) -> str:
    if result.from_cache:
        return "SKIPPED_ALREADY_PROCESSED"
    if result.error:
        return "ERROR"
    if result.no_match or result.api_lat is None or result.api_lon is None:
        return "NO_MATCH"
    if distance_meters is None:
        return "ERROR"
    if distance_meters > rules.check_distance_m:
        return "BAD"
    if distance_meters > rules.ok_distance_m:
        return "CHECK"
    if (
        result.confidence is not None
        and rules.medium_confidence_min <= result.confidence < rules.medium_confidence_max
    ):
        return "CHECK"
    confidence_ok = result.confidence is None or result.confidence >= rules.min_ok_confidence
    match_ok = not rules.ok_match_types or (result.match_type or "") in rules.ok_match_types
    if distance_meters <= rules.ok_distance_m and confidence_ok and match_ok:
        return "OK"
    return "CHECK"


def result_to_columns(
    provider: str,
    result: GeocodeResult,
    original_lat: float | None,
    original_lon: float | None,
    precheck_message: str | None,
    rules: ValidationRules,
) -> dict[str, Any]:
    distance = None
    if (
        original_lat is not None
        and original_lon is not None
        and result.api_lat is not None
        and result.api_lon is not None
    ):
        distance = haversine_meters(original_lat, original_lon, result.api_lat, result.api_lon)
    return {
        "API Provider": PROVIDERS.get(provider, provider),
        "API Latitude": result.api_lat,
        "API Longitude": result.api_lon,
        "API Address": result.formatted_address,
        "API Confidence": result.confidence,
        "API Street Confidence": result.confidence_street_level,
        "API Building Confidence": result.confidence_building_level,
        "API Match Type": result.match_type,
        "Distance Meters": round(distance, 2) if distance is not None else None,
        "Validation Status": determine_status(result, distance, rules),
        "Original Maps URL": google_maps_point_url(original_lat, original_lon),
        "API Maps URL": google_maps_point_url(result.api_lat, result.api_lon),
        "Compare Maps URL": google_maps_compare_url(original_lat, original_lon, result.api_lat, result.api_lon),
        "Processed At": result.processed_at,
        "Precheck": precheck_message,
        "Error": result.error,
    }


def make_excel_download(df: pd.DataFrame, precheck_df: pd.DataFrame) -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="validation")
        precheck_df.to_excel(writer, index=False, sheet_name="precheck")
    return buffer.getvalue()


def make_fixed_input_download(df: pd.DataFrame, mapping: dict[str, str | None], postal_format: str = "standard") -> bytes:
    fixed_df = apply_safe_postal_fixes(df, mapping, postal_format)
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        fixed_df.to_excel(writer, index=False, sheet_name="fixed_input")
    return buffer.getvalue()


def make_fixed_input_csv_download(df: pd.DataFrame, mapping: dict[str, str | None], postal_format: str = "standard") -> bytes:
    fixed_df = apply_safe_postal_fixes(df, mapping, postal_format)
    return fixed_df.to_csv(index=False).encode("utf-8-sig")


def format_coord_for_xml(value: Any) -> str:
    number = as_float(value)
    if number is None:
        return ""
    return f"{number:.4f}"


def build_data_worksheet_xml(rows: list[dict[str, str]]) -> str:
    expanded_row_count = max(len(rows) + 1, 2)
    row_xml = [
        '   <Row ss:AutoFitHeight="0" ss:Height="32.25" ss:StyleID="s64">',
        '    <Cell ss:StyleID="s65"><Data ss:Type="String">Type</Data><NamedCell',
        '      ss:Name="_FilterDatabase"/></Cell>',
        '    <Cell ss:StyleID="s65"><Data ss:Type="String">Location ID</Data><NamedCell',
        '      ss:Name="_FilterDatabase"/></Cell>',
        '    <Cell ss:StyleID="s65"><Data ss:Type="String">Latitude</Data><NamedCell',
        '      ss:Name="_FilterDatabase"/></Cell>',
        '    <Cell ss:StyleID="s65"><Data ss:Type="String">Longitude</Data><NamedCell',
        '      ss:Name="_FilterDatabase"/></Cell>',
        "   </Row>",
    ]
    for row in rows:
        row_xml.extend(
            [
                '   <Row ss:AutoFitHeight="0" ss:StyleID="s63">',
                f'    <Cell ss:StyleID="s66"><Data ss:Type="String">{xml_escape(row["Type"])}</Data></Cell>',
                f'    <Cell ss:StyleID="s66"><Data ss:Type="String">{xml_escape(row["Location ID"])}</Data></Cell>',
                f'    <Cell ss:StyleID="s66"><Data ss:Type="String">{xml_escape(row["Latitude"])}</Data></Cell>',
                f'    <Cell ss:StyleID="s66"><Data ss:Type="String">{xml_escape(row["Longitude"])}</Data></Cell>',
                "   </Row>",
            ]
        )
    if not rows:
        row_xml.extend(
            [
                '   <Row ss:AutoFitHeight="0">',
                '    <Cell ss:Index="2" ss:StyleID="s66"/>',
                "   </Row>",
            ]
        )

    return f""" <Worksheet ss:Name="Data">
  <Names>
   <NamedRange ss:Name="_FilterDatabase" ss:RefersTo="=Data!R1C1:R1C4"
    ss:Hidden="1"/>
  </Names>
  <Table ss:ExpandedColumnCount="4" ss:ExpandedRowCount="{expanded_row_count}" x:FullColumns="1"
   x:FullRows="1" ss:StyleID="s63" ss:DefaultColumnWidth="63"
   ss:DefaultRowHeight="15">
   <Column ss:StyleID="s63" ss:Width="27.75"/>
   <Column ss:StyleID="s63" ss:Width="364.5"/>
   <Column ss:StyleID="s63" ss:AutoFitWidth="0" ss:Width="73.5"/>
   <Column ss:StyleID="s63" ss:AutoFitWidth="0" ss:Width="84"/>
{chr(10).join(row_xml)}
  </Table>
  <WorksheetOptions xmlns="urn:schemas-microsoft-com:office:excel">
   <PageSetup>
    <Header x:Margin="0.3"/>
    <Footer x:Margin="0.3"/>
    <PageMargins x:Bottom="0.75" x:Left="0.7" x:Right="0.7" x:Top="0.75"/>
   </PageSetup>
   <Unsynced/>
   <Print>
    <ValidPrinterInfo/>
    <HorizontalResolution>600</HorizontalResolution>
    <VerticalResolution>600</VerticalResolution>
   </Print>
   <Selected/>
   <FreezePanes/>
   <FrozenNoSplit/>
   <SplitHorizontal>1</SplitHorizontal>
   <TopRowBottomPane>1</TopRowBottomPane>
   <ActivePane>2</ActivePane>
   <Panes>
    <Pane>
     <Number>3</Number>
    </Pane>
    <Pane>
     <Number>2</Number>
     <ActiveRow>8</ActiveRow>
     <ActiveCol>2</ActiveCol>
    </Pane>
   </Panes>
   <ProtectObjects>False</ProtectObjects>
   <ProtectScenarios>False</ProtectScenarios>
  </WorksheetOptions>
  <AutoFilter x:Range="R1C1:R{expanded_row_count}C4" xmlns="urn:schemas-microsoft-com:office:excel">
  </AutoFilter>
 </Worksheet>"""


def make_change_shipping_location_xml(result_df: pd.DataFrame, location_id_column: str | None) -> bytes:
    if not XML_TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"XML template not found: {XML_TEMPLATE_PATH}")
    if not location_id_column or location_id_column not in result_df.columns:
        raise ValueError("Location ID column is required for XML export")

    allowed_statuses = {"OK", "CHECK", "SKIPPED_ALREADY_PROCESSED"}
    rows: list[dict[str, str]] = []
    for _, row in result_df.iterrows():
        status = as_text(row.get("Validation Status"))
        if status not in allowed_statuses:
            continue
        lat = format_coord_for_xml(row.get("API Latitude"))
        lon = format_coord_for_xml(row.get("API Longitude"))
        location_id = as_text(row.get(location_id_column))
        if not location_id or not lat or not lon:
            continue
        rows.append({"Type": "H", "Location ID": location_id, "Latitude": lat, "Longitude": lon})

    template = XML_TEMPLATE_PATH.read_text(encoding="utf-8")
    replacement = build_data_worksheet_xml(rows)
    updated = re.sub(
        r' <Worksheet ss:Name="Data">.*?</Worksheet>',
        replacement,
        template,
        count=1,
        flags=re.DOTALL,
    )
    return updated.encode("utf-8")


def guess_location_id_column(df: pd.DataFrame) -> str | None:
    for column in df.columns:
        normalized = normalize_col_name(column)
        if normalized in {"location id", "location_id", "loc id", "site id"}:
            return column
    for column in df.columns:
        if "location" in normalize_col_name(column) and "id" in normalize_col_name(column):
            return column
    return None


def main() -> None:
    st.set_page_config(page_title="Geocoding Coordinate Validator 2.5", layout="wide")
    init_cache()

    lang = st.sidebar.selectbox(
        "Language / Jezyk",
        ["en", "pl"],
        format_func=lambda code: "English" if code == "en" else "Polski",
        help="Choose the UI language. Default labels and exports remain compatible across languages.",
    )
    st.title(tr(lang, "title"))
    st.caption(tr(lang, "caption"))

    with st.expander("1. Provider and API profile", expanded=True):
        provider = st.selectbox(
            tr(lang, "provider"),
            list(PROVIDERS.keys()),
            format_func=provider_label,
            help="Geoapify is verified. Other providers are marked not available now until they are checked with real keys and production data.",
        )
        provider_meta = PROVIDER_STATUS.get(provider, {})
        if provider_meta.get("status") != "available":
            st.warning(f"{PROVIDERS.get(provider, provider)} is marked as not available now. {provider_meta.get('note', '')}")
        else:
            st.success(provider_meta.get("note", "Provider available."))

        profiles = list_api_profiles(provider)
        profile_names = [""] + [profile["profile_name"] for profile in profiles]
        profile_col1, profile_col2, profile_col3 = st.columns([1.2, 1.2, 1])
        selected_profile = profile_col1.selectbox(
            "Local API profile",
            profile_names,
            format_func=lambda value: value or "-- no saved profile --",
            help="Optional local profile saved in geoapify_cache.sqlite. Use it only on a trusted computer because the key is stored locally.",
        )
        if selected_profile:
            if profile_col2.button("Load selected API profile", help="Fills the API key field from the selected local profile."):
                st.session_state[f"api_key_{provider}"] = load_api_profile_key(provider, selected_profile)
                st.session_state[f"profile_name_{provider}"] = selected_profile
                st.rerun()
        else:
            profile_col2.caption("Select a saved profile to load it.")
        api_key = st.text_input(
            tr(lang, "api_key"),
            type="password",
            key=f"api_key_{provider}",
            help="API key is used for provider calls. It is saved only if you explicitly click Save local API profile.",
        )
        profile_name_key = f"profile_name_{provider}"
        if profile_name_key not in st.session_state:
            st.session_state[profile_name_key] = selected_profile or "default"
        profile_name = profile_col3.text_input(
            "Profile name",
            key=profile_name_key,
            help="Name used to save or update this provider key locally.",
        )
        if api_key:
            if st.button("Save local API profile", help="Stores the current key locally in geoapify_cache.sqlite for this provider."):
                if profile_name.strip():
                    save_api_profile(provider, profile_name.strip(), api_key)
                    st.success("API profile saved locally.")
                else:
                    st.warning("Enter profile name before saving.")
        else:
            st.caption("Enter an API key to enable saving a local profile.")
        timeout_seconds = st.number_input("API timeout (s)", min_value=5, value=20, step=5, help="Maximum wait time for a single provider response.")

    with st.expander("2. Project and session", expanded=True):
        if "project_name" not in st.session_state:
            st.session_state["project_name"] = "default-project"
        session_col1, session_col2 = st.columns([1, 1])
        project_name = session_col1.text_input("Project / session name", key="project_name", help="Use a project or stage name so exports can be tied to one validation session.")
        if "current_session_id" not in st.session_state:
            st.session_state["current_session_id"] = new_session_id(project_name)
        if session_col2.button("Create new session", help="Creates a new Session ID. Use this for a new client, project, or validation stage."):
            st.session_state["current_session_id"] = new_session_id(project_name)
            st.session_state.pop("last_result_df", None)
            st.session_state.pop("last_precheck_df", None)
            st.rerun()
        session_id = st.text_input("Session ID", key="current_session_id", help="Results are stored under this ID and exports from previous sessions can be downloaded later.")

        sessions = list_validation_sessions()
        selected_previous_session: dict[str, Any] | None = None
        if sessions:
            session_labels = [""] + [
                f"{item['project_name']} | {item['session_id']} | {item['updated_at']}"
                for item in sessions
            ]
            selected_session_label = st.selectbox(
                "Previous sessions / projects",
                session_labels,
                key="previous_session_label",
                help="Select a stored validation session by project name, Session ID, and last update time.",
            )
            if selected_session_label:
                selected_index = session_labels.index(selected_session_label) - 1
                selected_previous_session = sessions[selected_index]
                if st.button("Use as active session", help="Loads this previous Session ID and project name as the active session for continuing work."):
                    st.session_state["current_session_id"] = selected_previous_session["session_id"]
                    st.session_state["project_name"] = selected_previous_session["project_name"]
                    previous_df = load_validation_session_results(selected_previous_session["session_id"])
                    if not previous_df.empty:
                        st.session_state["last_result_df"] = previous_df
                        st.session_state["last_precheck_df"] = pd.DataFrame()
                        st.session_state["last_session_id"] = selected_previous_session["session_id"]
                        st.session_state["last_location_id_column"] = guess_location_id_column(previous_df)
                    st.rerun()
        else:
            selected_previous_session = None
            st.caption("No previous sessions found yet.")

        if selected_previous_session:
            previous_df = load_validation_session_results(selected_previous_session["session_id"])
            with st.container():
                st.write(
                    f"Selected project: **{selected_previous_session['project_name']}**  \n"
                    f"Session ID: `{selected_previous_session['session_id']}`  \n"
                    f"Provider: **{PROVIDERS.get(selected_previous_session['provider'], selected_previous_session['provider'])}**"
                )
                if previous_df.empty:
                    st.warning("This session exists but does not have saved rows yet.")
                else:
                    pc1, pc2, pc3 = st.columns(3)
                    pc1.metric("Rows", len(previous_df))
                    pc2.metric("OK", int((previous_df.get("Validation Status", pd.Series(dtype=str)) == "OK").sum()))
                    pc3.metric("Updated", selected_previous_session["updated_at"])
                    previous_search = st.text_input("Search selected session", help="Partial, case-insensitive search across the saved session.")
                    st.dataframe(filter_dataframe_text(previous_df, previous_search).head(50), use_container_width=True)
                    export_col1, export_col2 = st.columns(2)
                    export_col1.download_button(
                        "Download selected session Excel",
                        data=make_excel_download(previous_df, pd.DataFrame()),
                        file_name=f"validation_{selected_previous_session['session_id']}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        help="Downloads the rows saved under this Session ID only.",
                    )
                    previous_location_id_column = guess_location_id_column(previous_df)
                    if previous_location_id_column:
                        export_col2.download_button(
                            "Download selected session XML",
                            data=make_change_shipping_location_xml(previous_df, previous_location_id_column),
                            file_name=f"change_shipping_location_{datetime.now().strftime('%Y%m%d')}.xml",
                            mime="application/xml",
                            help="Creates XML from the selected previous session without calling any API.",
                        )

    with st.expander("3. Input file", expanded=True):
        postal_format = st.radio(
            "Postal code format",
            list(POSTAL_FORMATS.keys()),
            format_func=lambda key: POSTAL_FORMATS[key],
            horizontal=True,
            help="Choose how postal-code fixes are written into API addresses and fixed input files. Compact removes spaces and hyphens, e.g. 00-123 becomes 00123.",
        )

        uploaded_file = st.file_uploader(
            tr(lang, "upload"),
            type=["xlsx", "xlsm", "xls", "csv", "json"],
            help="Upload XLSX, CSV, or JSON. The next step maps your columns to the required address fields.",
        )
    if uploaded_file is None:
        st.info(tr(lang, "file_help"))
        return

    try:
        df = load_input_file(uploaded_file)
    except Exception as exc:
        st.error(str(exc))
        return

    with st.expander("3a. Preview and manual edits", expanded=True):
        st.subheader(tr(lang, "preview"))
        preview_search = st.text_input("Search preview", help="Partial, case-insensitive search across all input columns.")
        preview_df = filter_dataframe_text(df, preview_search)
        st.caption(f"Showing {min(50, len(preview_df))} of {len(preview_df)} matching rows.")
        st.dataframe(preview_df.head(50), use_container_width=True)
        if st.checkbox(
            "Edit input data before pre-check (manual lat/lon or postal fixes)",
            help="Use this when coordinates are missing or when you want to manually correct values before validation. Changes are used for this session only unless you download a fixed file.",
        ):
            st.info("Edit cells below, then continue to mapping/pre-check. To keep postal-code fixes as a file, use the fixed XLSX/CSV download buttons shown in Pre-check.")
            df = st.data_editor(df, use_container_width=True, num_rows="fixed", height=420)

    guessed_mapping = guess_column_mapping(df)
    with st.expander("4. Column mapping", expanded=True):
        st.subheader(tr(lang, "mapping"))
        options = [""] + list(df.columns)
        mapping: dict[str, str | None] = {}
        mapping_columns = st.columns(4)
        for offset, (field, config) in enumerate(CANONICAL_FIELDS.items()):
            default = guessed_mapping.get(field)
            index = options.index(default) if default in options else 0
            label_suffix = " *" if config["required"] else " (optional; required only for XML)"
            with mapping_columns[offset % 4]:
                mapping[field] = st.selectbox(
                    f"{config['label']}{label_suffix}",
                    options,
                    index=index,
                    format_func=lambda value: value or "-- not mapped --",
                    key=f"mapping_{field}",
                    help=f"Map the input column that represents {config['label']}. Location ID is optional for validation but required for change_shipping_location XML.",
                ) or None

    missing_required_mapping = [
        config["label"]
        for field, config in CANONICAL_FIELDS.items()
        if config["required"] and not mapping.get(field)
    ]
    if missing_required_mapping:
        st.warning(f"Map required fields: {', '.join(missing_required_mapping)}")
        return

    with st.expander("5. Pre-check", expanded=True):
        precheck_df = build_precheck(df, mapping, postal_format)
        precheck_issues = precheck_df[precheck_df["Severity"] != "OK"]
        precheck_errors = precheck_df[precheck_df["Severity"] == "ERROR"]
        precheck_warnings = precheck_df[precheck_df["Severity"] == "WARNING"]
        suggested_fix_count = int((precheck_df["Suggested Postal Code"] != "").sum())

        st.subheader(tr(lang, "precheck"))
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric(tr(lang, "records"), len(df))
        c2.metric("OK", int((precheck_df["Severity"] == "OK").sum()))
        c3.metric("Warnings", len(precheck_warnings))
        c4.metric(tr(lang, "invalid"), len(precheck_errors))
        c5.metric("Postal fixes", suggested_fix_count)
        if len(precheck_issues):
            st.caption("Pre-check issues are grouped by normalized country so non-Polish postal-code problems do not get hidden in long files.")
            summary = (
                precheck_issues.groupby(["Normalized Country", "Severity"], dropna=False)
                .size()
                .reset_index(name="Rows")
                .sort_values(["Severity", "Normalized Country"])
            )
            st.dataframe(summary, use_container_width=True, hide_index=True)

            filter_col1, filter_col2, filter_col3, filter_col4 = st.columns(4)
            country_options = ["All"] + sorted(precheck_issues["Normalized Country"].dropna().astype(str).unique().tolist())
            severity_options = ["All"] + sorted(precheck_issues["Severity"].dropna().astype(str).unique().tolist())
            selected_issue_country = filter_col1.selectbox(
                "Pre-check country filter",
                country_options,
                help="Filter issue rows by the normalized country code used for postal-code validation.",
            )
            selected_issue_severity = filter_col2.selectbox(
                "Pre-check severity filter",
                severity_options,
                help="Show all issues, only ERROR rows, or only WARNING rows.",
            )
            issue_search = filter_col3.text_input("Search pre-check", help="Partial, case-insensitive search in issue rows.")
            issue_row_limit = filter_col4.number_input(
                "Issue rows to show",
                min_value=50,
                max_value=max(50, len(precheck_issues)),
                value=min(500, max(50, len(precheck_issues))),
                step=50,
                help="Increase this if issues from later parts of the file are not visible.",
            )
            visible_issues = precheck_issues.copy()
            if selected_issue_country != "All":
                visible_issues = visible_issues[visible_issues["Normalized Country"].astype(str) == selected_issue_country]
            if selected_issue_severity != "All":
                visible_issues = visible_issues[visible_issues["Severity"].astype(str) == selected_issue_severity]
            visible_issues = filter_dataframe_text(visible_issues, issue_search)
            st.dataframe(visible_issues.head(int(issue_row_limit)), use_container_width=True, hide_index=True)
        if suggested_fix_count:
            st.write("Postal-code fixed input")
            st.write(
                "The app can create a corrected copy of your input with suggested postal-code fixes. "
                "Download XLSX if you use Excel. Download CSV only if your downstream process expects CSV. "
                "After downloading, upload the fixed file again if you want the pre-check to run on the corrected data."
            )
            fix_col1, fix_col2 = st.columns(2)
            fix_col1.download_button(
                "Download fixed input XLSX",
                data=make_fixed_input_download(df, mapping, postal_format),
                file_name=f"fixed_input_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                help="Recommended for Excel users. Keeps postal codes as text so leading zeros are preserved.",
            )
            fix_col2.download_button(
                "Download fixed input CSV",
                data=make_fixed_input_csv_download(df, mapping, postal_format),
                file_name=f"fixed_input_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv",
                help="Use only when CSV is required. Open carefully in Excel because Excel can auto-convert postal codes.",
            )

    with st.expander("6. Validation scope and settings", expanded=True):
        scope_col1, scope_col2, scope_col3, scope_col4 = st.columns(4)
        row_start = scope_col1.number_input(
            "From Excel row",
            min_value=2,
            max_value=max(2, len(df) + 1),
            value=2,
            step=1,
            help="Excel-style row number. Row 1 is the header, so data starts at row 2.",
        )
        row_end = scope_col2.number_input(
            "To Excel row",
            min_value=2,
            max_value=max(2, len(df) + 1),
            value=len(df) + 1,
            step=1,
            help="Only rows inside this range are validated and exported in the current run.",
        )
        scope_search = scope_col3.text_input(
            "Scope search",
            help="Partial, case-insensitive filter before validation. Useful for demoing a specific Location ID, city, street, or customer.",
        )
        scope_limit = scope_col4.number_input(
            "Max rows to process",
            min_value=1,
            max_value=max(1, len(df)),
            value=min(250, max(1, len(df))),
            step=25,
            help="Limits total rows processed in this run. This is separate from API-call limits.",
        )
        scope_statuses = st.multiselect(
            "Pre-check statuses to include",
            ["OK", "WARNING", "ERROR"],
            default=["OK", "WARNING", "ERROR"],
            help="Use this to demo only clean rows, only warning rows, or include errors in the result export.",
        )
        scope_cache_mode = st.radio(
            "Cache scope",
            ["All scoped rows", "Only rows already in cache", "Only rows not in cache"],
            horizontal=True,
            help="This filters the rows selected for validation/export. API limits still apply inside the selected scope.",
        )

    valid_addresses_all: dict[int, str] = {}
    legacy_addresses_all: dict[int, str] = {}
    precheck_messages: dict[int, str | None] = {}
    for index, row in df.iterrows():
        severity, message, _suggested_fix = precheck_row(row, mapping, postal_format)
        precheck_messages[index] = message
        if severity != "ERROR":
            valid_addresses_all[index] = cache_address_for_validation(row, mapping, postal_format)
            legacy_addresses_all[index] = build_address(row, mapping)

    cache_map = get_cached_results(provider, list(valid_addresses_all.values()) + list(legacy_addresses_all.values()))

    scoped_indices = [
        index
        for index in df.index
        if int(index) + 2 >= int(row_start)
        and int(index) + 2 <= int(row_end)
        and precheck_df.at[index, "Severity"] in scope_statuses
    ]
    scoped_df = df.loc[scoped_indices].copy()
    if scope_search.strip():
        scoped_df = filter_dataframe_text(scoped_df, scope_search)
        scoped_indices = list(scoped_df.index)
    if scope_cache_mode != "All scoped rows":
        filtered_indices = []
        for index in scoped_indices:
            address = valid_addresses_all.get(index)
            in_cache = bool(address and (address in cache_map or legacy_addresses_all.get(index) in cache_map))
            if scope_cache_mode == "Only rows already in cache" and in_cache:
                filtered_indices.append(index)
            if scope_cache_mode == "Only rows not in cache" and not in_cache:
                filtered_indices.append(index)
        scoped_indices = filtered_indices
        scoped_df = df.loc[scoped_indices].copy()
    scoped_indices = scoped_indices[: int(scope_limit)]
    scoped_df = df.loc[scoped_indices].copy()
    scoped_precheck_df = precheck_df.loc[scoped_indices].copy()

    valid_addresses = {
        index: address
        for index, address in valid_addresses_all.items()
        if index in set(scoped_indices)
    }
    legacy_addresses = {
        index: address
        for index, address in legacy_addresses_all.items()
        if index in set(scoped_indices)
    }
    cached_records = sum(
        1
        for index, address in valid_addresses.items()
        if address in cache_map or legacy_addresses.get(index) in cache_map
    )
    unique_addresses_to_call = {
        address
        for index, address in valid_addresses.items()
        if address not in cache_map and legacy_addresses.get(index) not in cache_map
    }
    records_to_call = len(unique_addresses_to_call)

    with st.expander("7. Cache estimate and validation rules", expanded=True):
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Scoped rows", len(scoped_df))
        m2.metric(tr(lang, "cached"), cached_records)
        m3.metric(tr(lang, "to_api"), records_to_call)
        m4.metric(tr(lang, "credits"), records_to_call)
        m5.metric("Cache file", CACHE_PATH.name)
        if records_to_call > 3000:
            st.warning(tr(lang, "warning_3000"))

        st.subheader(tr(lang, "settings"))
        pcol1, pcol2, pcol3, pcol4 = st.columns(4)
        max_api_records = pcol1.number_input("Max API calls this session", min_value=0, value=2900, step=100, help="Caps paid/new API calls for this session. Cached rows do not count.")
        delay_seconds = pcol2.number_input("Minimum request interval (s)", min_value=0.25, value=0.25, step=0.05, format="%.2f", help="0.25 seconds means at most 4 requests per second.")
        ok_threshold_m = pcol3.number_input("OK max distance (m)", min_value=0.0, value=50.0, step=10.0, help="Rows within this distance can be OK if confidence/match rules also pass.")
        check_threshold_m = pcol4.number_input("CHECK max distance (m)", min_value=0.0, value=250.0, step=10.0, help="Rows above this distance become BAD. Rows between OK and CHECK become CHECK.")

        rcol1, rcol2, rcol3 = st.columns(3)
        min_ok_confidence = rcol1.number_input("Minimum OK confidence", min_value=0.0, max_value=1.0, value=0.8, step=0.05, help="If provider confidence is available, OK requires at least this value.")
        medium_confidence_min = rcol2.number_input("Medium confidence from", min_value=0.0, max_value=1.0, value=0.5, step=0.05, help="Start of the medium-confidence band marked as CHECK.")
        medium_confidence_max = rcol3.number_input("Medium confidence to", min_value=0.0, max_value=1.0, value=0.8, step=0.05, help="End of the medium-confidence band marked as CHECK.")
        ok_match_types = st.multiselect(
            "Accepted match types for OK",
            sorted(OK_MATCH_TYPES),
            default=sorted(OK_MATCH_TYPES),
            help="Only these provider match types can produce OK. Others become CHECK unless distance is BAD.",
        )

    if check_threshold_m < ok_threshold_m:
        st.error("CHECK distance must be greater than or equal to OK distance.")
        return
    if row_end < row_start:
        st.error("Scope end row must be greater than or equal to start row.")
        return
    if scoped_df.empty:
        st.warning("The current validation scope is empty. Adjust row range, search, status, or cache filters.")
        return

    rules = ValidationRules(
        ok_distance_m=ok_threshold_m,
        check_distance_m=check_threshold_m,
        min_ok_confidence=min_ok_confidence,
        medium_confidence_min=medium_confidence_min,
        medium_confidence_max=medium_confidence_max,
        ok_match_types=set(ok_match_types),
    )

    if st.button(tr(lang, "start"), type="primary"):
        if not api_key and records_to_call > 0 and max_api_records > 0:
            st.error(tr(lang, "need_key"))
            return
        upsert_validation_session(session_id, project_name, provider, uploaded_file.name)

        result_df = scoped_df.copy()
        for column in RESULT_COLUMNS:
            if column not in result_df.columns:
                result_df[column] = None

        progress_bar = st.progress(0)
        status_box = st.empty()
        counters_box = st.empty()
        counters = {"processed": 0, "from_cache": 0, "called_api": 0, "errors": 0, "remaining": records_to_call}
        stop_processing = False
        update_every = 10

        with requests.Session() as session:
            total_rows = len(result_df)
            for position, (index, row) in enumerate(result_df.iterrows(), start=1):
                severity, precheck_message, _suggested_fix = precheck_row(row, mapping, postal_format)
                if severity == "ERROR":
                    result = GeocodeResult(processed_at=utc_now_iso(), error=precheck_message)
                    counters["errors"] += 1
                    for column, value in result_to_columns(
                        provider,
                        result,
                        None,
                        None,
                        precheck_message,
                        rules,
                    ).items():
                        result_df.at[index, column] = value
                    counters["processed"] += 1
                else:
                    original_lat = as_float(mapped_value(row, mapping, "latitude"))
                    original_lon = as_float(mapped_value(row, mapping, "longitude"))
                    normalized_address = cache_address_for_validation(row, mapping, postal_format)
                    original_address = fixed_address_display(row, mapping, postal_format)
                    cached_result = cache_map.get(normalized_address) or cache_map.get(build_address(row, mapping))
                    api_elapsed_seconds = None

                    if cached_result is not None:
                        result = cached_result
                        counters["from_cache"] += 1
                    elif counters["called_api"] >= max_api_records:
                        result = None
                    else:
                        api_started = time.perf_counter()
                        result = call_provider(
                            provider,
                            row,
                            mapping,
                            original_address,
                            api_key,
                            session,
                            int(timeout_seconds),
                        )
                        api_elapsed_seconds = time.perf_counter() - api_started
                        if should_cache_result(result):
                            save_cache_result(provider, normalized_address, original_address, result)
                            cache_map[normalized_address] = replace(
                                result,
                                from_cache=True,
                                no_match=result.no_match or result.api_lat is None or result.api_lon is None,
                            )
                            counters["remaining"] = max(counters["remaining"] - 1, 0)
                        counters["called_api"] += 1
                        if result.error:
                            counters["errors"] += 1
                        if result.error and ("limit exceeded" in result.error.lower() or "invalid" in result.error.lower()):
                            stop_processing = True

                    if result is None:
                        result_df.at[index, "Error"] = "Not processed in this session; increase the session limit or continue later"
                    else:
                        for column, value in result_to_columns(
                            provider,
                            result,
                            original_lat,
                            original_lon,
                            precheck_message,
                            rules,
                        ).items():
                            result_df.at[index, column] = value
                        counters["processed"] += 1

                    if result is not None and cached_result is None and api_elapsed_seconds is not None and not stop_processing:
                        time.sleep(max(float(delay_seconds) - api_elapsed_seconds, 0))

                save_validation_session_row(session_id, int(index) + 2, result_df.loc[index].to_dict())

                if position % update_every == 0 or position == total_rows or stop_processing:
                    progress_bar.progress(min(position / total_rows, 1.0))
                    counters_box.write(
                        {
                            "processed": counters["processed"],
                            "from cache": counters["from_cache"],
                            "called API": counters["called_api"],
                            "errors": counters["errors"],
                            "remaining": counters["remaining"],
                        }
                    )

                if stop_processing:
                    status_box.error(tr(lang, "stopped"))
                    break

        if not stop_processing:
            status_box.success(tr(lang, "done"))

        st.session_state["last_result_df"] = result_df
        st.session_state["last_precheck_df"] = scoped_precheck_df
        st.session_state["last_session_id"] = session_id
        st.session_state["last_location_id_column"] = mapping.get("location_id") or guess_location_id_column(result_df)

    result_df = st.session_state.get("last_result_df")
    if isinstance(result_df, pd.DataFrame) and not result_df.empty:
        precheck_for_download = st.session_state.get("last_precheck_df")
        if not isinstance(precheck_for_download, pd.DataFrame):
            precheck_for_download = pd.DataFrame()
        result_session_id = st.session_state.get("last_session_id", session_id)
        with st.expander("8. Results and exports", expanded=True):
            st.subheader("Results")
            st.caption(f"Showing saved results for Session ID: {result_session_id}")
            summary_counts = result_summary(result_df)
            if summary_counts:
                sm_cols = st.columns(6)
                for column, status in zip(sm_cols, ["OK", "CHECK", "BAD", "ERROR", "NO_MATCH", "SKIPPED_ALREADY_PROCESSED"]):
                    column.metric(status, summary_counts.get(status, 0))

            result_filter_col1, result_filter_col2, result_filter_col3 = st.columns([1.4, 1, 1])
            result_search = result_filter_col1.text_input("Search results", help="Partial, case-insensitive search across visible result rows.")
            result_status_options = ["All"] + sorted(result_df["Validation Status"].dropna().astype(str).unique().tolist()) if "Validation Status" in result_df.columns else ["All"]
            result_status = result_filter_col2.selectbox("Result status filter", result_status_options)
            result_row_limit = result_filter_col3.number_input(
                "Result rows to show",
                min_value=25,
                max_value=max(25, len(result_df)),
                value=min(500, max(25, len(result_df))),
                step=25,
            )
            visible_results = filter_dataframe_text(result_df, result_search)
            if result_status != "All" and "Validation Status" in visible_results.columns:
                visible_results = visible_results[visible_results["Validation Status"].astype(str) == result_status]
            visible_results = result_display_dataframe(visible_results).head(int(result_row_limit))
            st.dataframe(
                style_result_rows(visible_results),
                use_container_width=True,
                column_config={
                    "Compare": st.column_config.LinkColumn("Compare", display_text="Open"),
                    "Original map": st.column_config.LinkColumn("Original", display_text="Open"),
                    "API map": st.column_config.LinkColumn("API", display_text="Open"),
                    "Distance": st.column_config.TextColumn("Distance", help="Meters below 1000 m, kilometers from 1000 m upward."),
                },
            )
            st.caption("Excel export includes all rows from the last validation scope. The visible table above can be searched and filtered for review/demo.")
            export_col1, export_col2 = st.columns(2)
            export_col1.download_button(
                tr(lang, "download"),
                data=make_excel_download(result_df, precheck_for_download),
                file_name=f"geocoding_validation_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"download_results_{result_session_id}",
                help="Downloads the current validation-scope results as Excel. This does not clear the session state.",
            )
            location_id_column = st.session_state.get("last_location_id_column") or guess_location_id_column(result_df)
            if location_id_column:
                try:
                    export_col2.download_button(
                        "Create change_shipping_location(datestamp).xml",
                        data=make_change_shipping_location_xml(result_df, location_id_column),
                        file_name=f"change_shipping_location_{datetime.now().strftime('%Y%m%d')}.xml",
                        mime="application/xml",
                        key=f"download_xml_{result_session_id}",
                        help="Creates XML from the visible validation-scope results. Location ID is required for this export.",
                    )
                except Exception as exc:
                    st.error(f"XML export unavailable: {exc}")
            else:
                st.warning("Map Location ID to enable change_shipping_location XML export. General Excel export does not require Location ID.")


if __name__ == "__main__":
    main()
