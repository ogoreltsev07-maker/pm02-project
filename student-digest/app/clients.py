"""Источники: Open-Meteo (погода), Overpass/OSM (места), Лань (HTML каталога)."""
import httpx

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
LAN_SEARCH_URL = "https://e.lanbook.com/search"  # TODO: уточни реальный URL поиска (DevTools)
LAN_QUERY = "программирование"
KAZAN = {"latitude": 55.7963, "longitude": 49.1088}
UA = {"User-Agent": "StudentDigest/1.0 (educational project)"}

OVERPASS_Q = """
[out:json][timeout:10];
(
  node["amenity"="library"](around:1000,55.7963,49.1088);
  node["amenity"="cafe"](around:1000,55.7963,49.1088);
  node["amenity"="fast_food"](around:1000,55.7963,49.1088);
);
out body 15;
"""

class ApiError(Exception):
    """Источник недоступен или вернул некорректные данные."""

async def _fetch(url, *, params=None, data=None, headers=None, retries=3, timeout=8.0):
    last = None
    for _ in range(retries):
        try:
            async with httpx.AsyncClient(timeout=timeout, headers=headers) as client:
                resp = (await client.post(url, data=data) if data is not None
                        else await client.get(url, params=params))
                resp.raise_for_status()
                return resp
        except httpx.HTTPError as e:
            last = e
    raise ApiError(str(last))

async def fetch_json(url, params=None, data=None, retries=3, timeout=8.0) -> dict:
    resp = await _fetch(url, params=params, data=data, retries=retries, timeout=timeout)
    try:
        return resp.json()
    except ValueError as e:
        raise ApiError(f"некорректный JSON: {e}")

async def fetch_text(url, params=None, retries=2, timeout=8.0) -> str:
    return (await _fetch(url, params=params, headers=UA, retries=retries, timeout=timeout)).text

async def get_weather() -> dict:
    return await fetch_json(WEATHER_URL, params={
        **KAZAN, "current": "temperature_2m,wind_speed_10m,weather_code"})

async def get_places() -> dict:
    return await fetch_json(OVERPASS_URL, data={"data": OVERPASS_Q}, retries=2, timeout=20.0)

async def get_books_html() -> str:
    return await fetch_text(LAN_SEARCH_URL, params={"query": LAN_QUERY})