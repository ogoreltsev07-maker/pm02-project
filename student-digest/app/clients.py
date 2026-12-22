"""Источники: Open-Meteo (погода + геокодинг), Nominatim (обратный геокодинг),
Overpass/OSM (места, несколько зеркал), ЭБС Лань (каталог /books)."""
import re
import httpx

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"

OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
OVERPASS_URL = OVERPASS_MIRRORS[0]

LAN_BASE = "https://e.lanbook.com"
LAN_SEARCH_URL = LAN_BASE + "/books"          # рабочий адрес каталога/поиска
LAN_SEARCH_PATHS = ["/books", "/search"]
LAN_QUERY_PARAMS = ["q", "query", "search", "text"]
LAN_TERM = "программирование"
BOOK_LINK_RE = re.compile(r"/(?:book|books)/\d+")

DEFAULT_CITY = {"name": "Казань", "lat": 55.7963, "lon": 49.1088}
# только ASCII: httpx кодирует заголовки в ASCII
UA = {"User-Agent": "StudentDigest/1.3 (educational project; contact: your@mail.ru)"}
BROWSER_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
    "Referer": LAN_BASE + "/",
}


class ApiError(Exception):
    """Источник недоступен, вернул некорректные данные или город не найден."""


async def _fetch(url, *, params=None, data=None, headers=None, retries=3, timeout=10.0):
    hdr = dict(UA)
    if headers:
        hdr.update(headers)
    last = None
    for _ in range(retries):
        try:
            async with httpx.AsyncClient(timeout=timeout, headers=hdr, follow_redirects=True) as client:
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


async def fetch_text(url, params=None, retries=2, timeout=12.0, headers=None) -> str:
    return (await _fetch(url, params=params, headers=headers, retries=retries, timeout=timeout)).text


async def geocode_city(name: str) -> dict:
    data = await fetch_json(GEOCODE_URL, params={
        "name": name, "count": 1, "language": "ru", "format": "json"})
    results = data.get("results") or []
    if not results:
        raise ApiError(f"город не найден: {name}")
    r = results[0]
    return {"name": r.get("name", name), "lat": r["latitude"], "lon": r["longitude"],
            "country": r.get("country", ""), "region": r.get("admin1", "")}


async def reverse_city(lat: float, lon: float) -> dict:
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
    """node + way: многие библиотеки и кафе нарисованы полигонами."""
    return f"""[out:json][timeout:25];
(
  node["amenity"="library"](around:{radius},{lat},{lon});
  way["amenity"="library"](around:{radius},{lat},{lon});
  node["amenity"="cafe"](around:{radius},{lat},{lon});
  way["amenity"="cafe"](around:{radius},{lat},{lon});
  node["amenity"="fast_food"](around:{radius},{lat},{lon});
  way["amenity"="fast_food"](around:{radius},{lat},{lon});
);
out center 30;"""


async def get_places(lat: float, lon: float, radius: int = 1500) -> dict:
    query = overpass_query(lat, lon, radius)
    last = None
    for url in OVERPASS_MIRRORS:
        try:
            return await fetch_json(url, data={"data": query}, retries=1, timeout=30.0)
        except ApiError as e:
            last = e                      # сервер перегружен -> пробуем зеркало
    raise last or ApiError("все зеркала Overpass недоступны")


async def fetch_books(term: str = LAN_TERM) -> tuple[str, bool]:
    """Возвращает (html, is_search). Перебирает адреса и имена параметров поиска;
    если поиск не отдаёт книг — берёт живой список каталога /books."""
    last = None
    for path in LAN_SEARCH_PATHS:
        for param in LAN_QUERY_PARAMS:
            try:
                html = await fetch_text(LAN_BASE + path, params={param: term},
                                        headers=BROWSER_HEADERS, retries=1, timeout=15.0)
            except ApiError as e:
                last = e
                continue
            if BOOK_LINK_RE.search(html):
                return html, True
            last = ApiError(f"{path}?{param}=…: страница без ссылок на книги")
    try:
        html = await fetch_text(LAN_SEARCH_URL, headers=BROWSER_HEADERS, retries=1, timeout=15.0)
        if BOOK_LINK_RE.search(html):
            return html, False
        last = ApiError("каталог /books открылся, но ссылок на книги нет (вероятно, JS-рендеринг)")
    except ApiError as e:
        last = e
    raise last or ApiError("каталог Лань недоступен")


async def get_books_html(term: str = LAN_TERM) -> str:
    html, _ = await fetch_books(term)
    return html