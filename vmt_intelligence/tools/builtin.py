"""Small, bounded built-in tools for the VMT agent runtime.

Network tools use fixed provider hosts and never accept arbitrary URLs. External
providers are opt-in at the API layer. No third-party package is required.
"""
from __future__ import annotations

import ast
from datetime import datetime, timezone
import json
import math
import os
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.error import HTTPError
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


MAX_RESPONSE_BYTES = 1_000_000
NETWORK_TIMEOUT = 8
PROVIDER_HOSTS = {
    "geocoding-api.open-meteo.com", "api.open-meteo.com",
    "api.search.brave.com", "api.frankfurter.app",
}


class _RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        return None


def _validate_provider_url(url: str) -> None:
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in PROVIDER_HOSTS
            or parsed.username or parsed.password or parsed.port not in (None, 443)):
        raise ValueError("External provider URL is not on the approved HTTPS host list.")


def _get_json(url: str, *, headers: dict[str, str] | None = None) -> dict:
    _validate_provider_url(url)
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "VMT-Intelligence/1.0", **(headers or {})})
    opener = build_opener(_RejectRedirects())
    try:
        with opener.open(request, timeout=NETWORK_TIMEOUT) as response:
            if response.geturl() != url:
                raise ValueError("Provider redirects are not permitted.")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        if 300 <= exc.code < 400:
            raise ValueError("Provider redirects are not permitted.") from exc
        raise
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("Provider response exceeded the configured size limit.")
    result = json.loads(raw)
    if not isinstance(result, dict):
        raise ValueError("Provider returned an unexpected response.")
    return result


def get_current_time(timezone_name: str = "Africa/Johannesburg") -> dict:
    """Return the current wall-clock time and UTC offset for an IANA timezone."""
    try:
        zone = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("Unknown IANA timezone.") from exc
    now = datetime.now(zone)
    return {
        "timezone": timezone_name,
        "datetime": now.isoformat(timespec="seconds"),
        "utc_offset": now.strftime("%z"),
        "weekday": now.strftime("%A"),
    }


_ALLOWED_BINARY = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Mod: lambda a, b: a % b,
    ast.Pow: lambda a, b: a ** b,
}
_ALLOWED_UNARY = {ast.UAdd: lambda a: a, ast.USub: lambda a: -a}


def calculate(expression: str) -> dict:
    """Evaluate a small arithmetic expression without eval or code execution."""
    if not expression or len(expression) > 160:
        raise ValueError("Expression must contain 1 to 160 characters.")
    try:
        root = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError("Invalid arithmetic expression.") from exc
    nodes = list(ast.walk(root))
    if len(nodes) > 40:
        raise ValueError("Expression is too complex.")
    def visit(node):
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            value = float(node.value)
        elif isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINARY:
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Pow) and (abs(right) > 8 or abs(left) > 1_000_000):
                raise ValueError("Exponentiation is outside the safe range.")
            value = _ALLOWED_BINARY[type(node.op)](left, right)
        elif isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
            value = _ALLOWED_UNARY[type(node.op)](visit(node.operand))
        else:
            raise ValueError("Only numeric literals and basic arithmetic operators are allowed.")
        if not math.isfinite(value) or abs(value) > 1e15:
            raise ValueError("Calculation result is outside the safe numeric range.")
        return value
    try:
        result = visit(root)
    except (ZeroDivisionError, OverflowError) as exc:
        raise ValueError("Arithmetic operation is undefined or out of range.") from exc
    return {"expression": expression, "result": result}


_UNIT_FACTORS = {
    "m": ("length", 1.0), "km": ("length", 1000.0), "cm": ("length", 0.01),
    "mm": ("length", 0.001), "mi": ("length", 1609.344), "ft": ("length", 0.3048),
    "in": ("length", 0.0254),
    "kg": ("mass", 1.0), "g": ("mass", 0.001), "lb": ("mass", 0.45359237),
    "oz": ("mass", 0.028349523125),
    "m/s": ("speed", 1.0), "km/h": ("speed", 1 / 3.6), "mph": ("speed", 0.44704),
    "c": ("temperature", None), "f": ("temperature", None), "k": ("temperature", None),
    "l": ("volume", 1.0), "ml": ("volume", 0.001), "m3": ("volume", 1000.0),
}


def convert_units(value: float, from_unit: str, to_unit: str) -> dict:
    """Convert supported length, mass, speed, volume and temperature units."""
    source, target = from_unit.strip().lower(), to_unit.strip().lower()
    if source not in _UNIT_FACTORS or target not in _UNIT_FACTORS:
        raise ValueError("Unsupported unit. Use documented SI/imperial unit symbols.")
    source_type, source_factor = _UNIT_FACTORS[source]
    target_type, target_factor = _UNIT_FACTORS[target]
    if source_type != target_type:
        raise ValueError("Units must belong to the same dimension.")
    amount = float(value)
    if not math.isfinite(amount) or abs(amount) > 1e12:
        raise ValueError("Value is outside the supported range.")
    if source_type == "temperature":
        to_c = {"c": lambda x: x, "f": lambda x: (x - 32) * 5 / 9, "k": lambda x: x - 273.15}
        from_c = {"c": lambda x: x, "f": lambda x: x * 9 / 5 + 32, "k": lambda x: x + 273.15}
        result = from_c[target](to_c[source](amount))
    else:
        result = amount * source_factor / target_factor
    return {"value": amount, "from": source, "to": target, "result": result}


def _geocode(location: str) -> dict:
    query = urlencode({"name": location, "count": 1, "language": "en", "format": "json"})
    data = _get_json(f"https://geocoding-api.open-meteo.com/v1/search?{query}")
    results = data.get("results") or []
    if not results:
        raise LookupError("No matching location was found.")
    place = results[0]
    return {
        "name": place.get("name"),
        "admin1": place.get("admin1"),
        "country": place.get("country"),
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "timezone": place.get("timezone", "UTC"),
    }


def get_weather(location: str) -> dict:
    """Fetch current conditions from Open-Meteo for a named place."""
    place = _geocode(location)
    query = urlencode({
        "latitude": place["latitude"], "longitude": place["longitude"],
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,weather_code,wind_speed_10m",
        "timezone": "auto",
    })
    data = _get_json(f"https://api.open-meteo.com/v1/forecast?{query}")
    return {"location": place, "current": data.get("current"), "units": data.get("current_units"),
            "source": "Open-Meteo", "source_url": "https://open-meteo.com/"}


def get_weather_forecast(location: str, days: int = 3) -> dict:
    """Fetch a daily forecast from Open-Meteo for a named place."""
    if not 1 <= days <= 7:
        raise ValueError("Forecast days must be between 1 and 7.")
    place = _geocode(location)
    query = urlencode({
        "latitude": place["latitude"], "longitude": place["longitude"],
        "forecast_days": days,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max",
        "timezone": "auto",
    })
    data = _get_json(f"https://api.open-meteo.com/v1/forecast?{query}")
    return {"location": place, "daily": data.get("daily"), "units": data.get("daily_units"),
            "source": "Open-Meteo", "source_url": "https://open-meteo.com/"}


def web_search(query: str, count: int = 5) -> dict:
    """Search the public web using Brave Search API; requires BRAVE_SEARCH_API_KEY."""
    key = os.getenv("BRAVE_SEARCH_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Web search is not configured. Set BRAVE_SEARCH_API_KEY.")
    if not query.strip() or len(query) > 500 or not 1 <= count <= 10:
        raise ValueError("Search query or result count is outside the supported range.")
    params = urlencode({"q": query, "count": count})
    data = _get_json(f"https://api.search.brave.com/res/v1/web/search?{params}",
                     headers={"X-Subscription-Token": key})
    results = []
    for item in (data.get("web") or {}).get("results", [])[:count]:
        results.append({
            "title": str(item.get("title", ""))[:300],
            "url": str(item.get("url", ""))[:1000],
            "description": str(item.get("description", ""))[:1000],
            "age": item.get("age"),
        })
    return {"query": query, "results": results, "source": "Brave Search", "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def search_news(query: str, count: int = 5, freshness: str = "pw") -> dict:
    """Search recent news via Brave News Search. freshness: pd, pw, pm or py."""
    key = os.getenv("BRAVE_SEARCH_API_KEY", "").strip()
    if not key:
        raise RuntimeError("News search is not configured. Set BRAVE_SEARCH_API_KEY.")
    if not query.strip() or len(query) > 500 or not 1 <= count <= 10:
        raise ValueError("News query or result count is outside the supported range.")
    if freshness not in {"pd", "pw", "pm", "py"}:
        raise ValueError("Freshness must be pd, pw, pm or py.")
    params = urlencode({"q": query, "count": count, "freshness": freshness})
    data = _get_json(f"https://api.search.brave.com/res/v1/news/search?{params}",
                     headers={"X-Subscription-Token": key})
    results = []
    for item in (data.get("results") or [])[:count]:
        results.append({"title": str(item.get("title", ""))[:300],
                        "url": str(item.get("url", ""))[:1000],
                        "description": str(item.get("description", ""))[:1000],
                        "published_at": item.get("page_age") or item.get("age"),
                        "source": item.get("meta_url", {}).get("hostname") if isinstance(item.get("meta_url"), dict) else None})
    return {"query": query, "freshness": freshness, "results": results,
            "source": "Brave News Search", "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def get_exchange_rate(base: str, quote: str) -> dict:
    """Return the latest reference FX rate from Frankfurter (ECB reference data)."""
    base_code, quote_code = base.strip().upper(), quote.strip().upper()
    if not base_code.isalpha() or len(base_code) != 3 or not quote_code.isalpha() or len(quote_code) != 3:
        raise ValueError("Use three-letter ISO 4217 currency codes.")
    if base_code == quote_code:
        return {"base": base_code, "quote": quote_code, "rate": 1.0, "date": None,
                "source": "Frankfurter", "source_url": "https://www.frankfurter.app/"}
    params = urlencode({"from": base_code, "to": quote_code})
    data = _get_json(f"https://api.frankfurter.app/latest?{params}")
    rates = data.get("rates") or {}
    if quote_code not in rates:
        raise LookupError("No exchange-rate data was returned for that currency pair.")
    return {"base": base_code, "quote": quote_code, "rate": rates[quote_code],
            "date": data.get("date"), "source": "Frankfurter (ECB reference rates)",
            "source_url": "https://www.frankfurter.app/"}
