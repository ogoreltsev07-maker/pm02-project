"""Источники: Open-Meteo (погода + геокодинг), Nominatim (обратный геокодинг),
Overpass/OSM (места), ЭБС Лань (HTML каталога)."""
import httpx

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

LAN_BASE = "https://e.lanbook.com"
LAN_SEARCH_URL = LAN_BASE + "/search"   # уточняется через tools/inspect_lan.py
LAN_QUERY_PARAM = "query"               # уточняется через tools/inspect_lan.py
LAN_TERM = "программирование"

DEFAULT_CITY = {"name": "Казань", "lat": 55.7963, "lon": 49.1088}
# ВАЖНО: только ASCII (httpx кодирует заголовки в ASCII) + контакт по правилам Nominatim
UA = {"User-Agent": "StudentDigest/1.2 (educational project; contact: your@mail.ru)"}


class ApiError(Exception):
    """Источник недоступен, вернул некорректные данные или город не найден."""


async def _fetch(url, *, params=None, data=None, retries=3, timeout=10.0):
    last = None
    for _ in range(retries):
        try:
            async with httpx.AsyncClient(timeout=timeout, headers=UA, follow_redirects=True) as client:
                resp = (await client.post(url, data=data) if data is not None
                        else await client.get(url, params=params))
                resp.raise_for_status()
                return resp
        except httpx.HTTPError as e:
            last = e
    raise ApiError(str(last))


async def fetch_json(url, params=None, data=None, retries=3, timeout=10.0) -> dict:
    resp = await _fetch(url, params=params, data=data, retries=retries, timeout=timeout)
    try:
        return resp.json()
    except ValueError as e:
        raise ApiError(f"некорректный JSON: {e}")


async def fetch_text(url, params=None, retries=2, timeout=12.0) -> str:
    return (await _fetch(url, params=params, retries=retries, timeout=timeout)).text


async def geocode_city(name: str) -> dict:
    """Город -> координаты (Open-Meteo Geocoding, без ключа)."""
    data = await fetch_json(GEOCODE_URL, params={
        "name": name, "count": 1, "language": "ru", "format": "json"})
    results = data.get("results") or []
    if not results:
        raise ApiError(f"город не найден: {name}")
    r = results[0]
    return {"name": r.get("name", name), "lat": r["latitude"], "lon": r["longitude"],
            "country": r.get("country", ""), "region": r.get("admin1", "")}


async def reverse_city(lat: float, lon: float) -> dict:
    """Координаты -> название города (Nominatim, без ключа)."""
    data = await fetch_json(REVERSE_URL, params={
        "lat": lat, "lon": lon, "format": "json", "accept-language": "ru", "zoom": 10}, retries=2)
    a = data.get("address", {})
    name = (a.get("city") or a.get("town") or a.get("village")
            or a.get("municipality") or data.get("name") or "Ваше местоположение")
    return {"name": name, "lat": lat, "lon": lon,
            "country": a.get("country", ""), "region": a.get("state", "")}


async def get_weather(lat: float, lon: float) -> dict:
    return await fetch_json(WEATHER_URL, params={
        "latitude": lat, "longitude": lon,
        "current": "temperature_2m,wind_speed_10m,weather_code"})


def overpass_query(lat: float, lon: float, radius: int) -> str:
    return f"""[out:json][timeout:15];
(
  node["amenity"="library"](around:{radius},{lat},{lon});
  node["amenity"="cafe"](around:{radius},{lat},{lon});
  node["amenity"="fast_food"](around:{radius},{lat},{lon});
);
out body 25;"""


async def get_places(lat: float, lon: float, radius: int = 1500) -> dict:
    return await fetch_json(OVERPASS_URL, data={"data": overpass_query(lat, lon, radius)},
                            retries=2, timeout=25.0)


async def get_books_html(term: str = LAN_TERM) -> str:
    return await fetch_text(LAN_SEARCH_URL, params={LAN_QUERY_PARAM: term})