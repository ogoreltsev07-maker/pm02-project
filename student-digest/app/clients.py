"""Источники данных. Оптимизировано: общий пул соединений, короткие таймауты,
параллельный перебор адресов и гонка зеркал Overpass."""
import asyncio
import re
import httpx

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"

OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
OVERPASS_URL = OVERPASS_MIRRORS[0]

BOOKS_SOURCE = "openlibrary"
OPENLIBRARY_URL = "https://openlibrary.org/search.json"

LAN_BASE = "https://e.lanbook.com"
LAN_SEARCH_URL = LAN_BASE + "/books"
LAN_SEARCH_PATHS = ["/books"]
LAN_QUERY_PARAMS = ["q", "query", "search", "text"]
LAN_TERM = "программирование"
BOOK_LINK_RE = re.compile(r"/(?:book|books)/\d+")

DEFAULT_CITY = {"name": "Казань", "lat": 55.7963, "lon": 49.1088}
UA = {"User-Agent": "StudentDigest/1.4 (educational project; contact: your@mail.ru)"}
BROWSER_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
    "Referer": LAN_BASE + "/",
}


class ApiError(Exception):
    """Источник недоступен, вернул некорректные данные или город не найден."""


_client: httpx.AsyncClient | None = None


def get_client() -> httpx.AsyncClient:
    """Один клиент на всё приложение: keep-alive, пул соединений, без TLS на каждый запрос."""
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(6.0, connect=3.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            headers=UA, follow_redirects=True)
    return _client


async def close_client():
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None


async def _first_ok(coros):
    """Гонка: первый успешный результат, остальные отменяем."""
    tasks = [asyncio.create_task(c) for c in coros]
    last = None
    try:
        for fut in asyncio.as_completed(tasks):
            try:
                return await fut
            except Exception as e:
                last = e
                continue
        raise ApiError(f"все варианты недоступны: {last}")
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _fetch(url, *, params=None, data=None, headers=None, retries=1, timeout=6.0):
    client = get_client()
    hdr = dict(headers or {})
    last = None
    for _ in range(retries):
        try:
            resp = (await client.post(url, data=data, headers=hdr, timeout=timeout)
                    if data is not None else
                    await client.get(url, params=params, headers=hdr, timeout=timeout))
            resp.raise_for_status()
            return resp
        except httpx.HTTPError as e:
            last = e
    raise ApiError(str(last))


async def fetch_json(url, params=None, data=None, retries=2, timeout=6.0) -> dict:
    resp = await _fetch(url, params=params, data=data, retries=retries, timeout=timeout)
    try:
        return resp.json()
    except ValueError as e:
        raise ApiError(f"некорректный JSON: {e}")


async def fetch_text(url, params=None, retries=1, timeout=6.0, headers=None) -> str:
    return (await _fetch(url, params=params, headers=headers, retries=retries, timeout=timeout)).text


async def geocode_city(name: str) -> dict:
    data = await fetch_json(GEOCODE_URL, params={
        "name": name, "count": 1, "language": "ru", "format": "json"}, timeout=5.0)
    results = data.get("results") or []
    if not results:
        raise ApiError(f"город не найден: {name}")
    r = results[0]
    return {"name": r.get("name", name), "lat": r["latitude"], "lon": r["longitude"],
            "country": r.get("country", ""), "region": r.get("admin1", "")}


async def reverse_city(lat: float, lon: float) -> dict:
    data = await fetch_json(REVERSE_URL, params={
        "lat": lat, "lon": lon, "format": "json", "accept-language": "ru", "zoom": 10},
        retries=1, timeout=5.0)
    a = data.get("address", {})
    name = (a.get("city") or a.get("town") or a.get("village")
            or a.get("municipality") or data.get("name") or "Ваше местоположение")
    return {"name": name, "lat": lat, "lon": lon,
            "country": a.get("country", ""), "region": a.get("state", "")}


async def get_weather(lat: float, lon: float) -> dict:
    return await fetch_json(WEATHER_URL, params={
        "latitude": lat, "longitude": lon,
        "current": "temperature_2m,wind_speed_10m,weather_code"}, retries=2, timeout=5.0)


def overpass_query(lat: float, lon: float, radius: int) -> str:
    return f"""[out:json][timeout:10];
(
  node["amenity"="library"](around:{radius},{lat},{lon});
  way["amenity"="library"](around:{radius},{lat},{lon});
  node["amenity"="cafe"](around:{radius},{lat},{lon});
  way["amenity"="cafe"](around:{radius},{lat},{lon});
  node["amenity"="fast_food"](around:{radius},{lat},{lon});
  way["amenity"="fast_food"](around:{radius},{lat},{lon});
);
out center 25;"""


def overpass_query(lat: float, lon: float, radius: int) -> str:
    """Два подзапроса вместо шести + node и way (полигоны)."""
    sel = '["amenity"~"^(library|cafe|fast_food)$"]'
    return f"""[out:json][timeout:20];
(
  node{sel}(around:{radius},{lat},{lon});
  way{sel}(around:{radius},{lat},{lon});
);
out center 30;"""


async def get_places(lat: float, lon: float, radius: int = 2000) -> dict:
    query = overpass_query(lat, lon, radius)

    async def probe(url):
        # HTTP-таймаут больше серверного, иначе обрываем запрос до ответа
        data = await fetch_json(url, data={"data": query}, retries=1, timeout=25.0)
        if not data.get("elements"):
            raise ApiError(f"{url}: пустой ответ")   # пустое зеркало не должно выигрывать гонку
        return data

    return await _first_ok([probe(u) for u in OVERPASS_MIRRORS])


_lan_combo: tuple[str, str] | None = None


async def fetch_books(term: str = LAN_TERM) -> tuple[str, bool]:
    """(html, is_search). Рабочая комбинация адреса и параметра запоминается."""
    global _lan_combo

    async def probe(path, param):
        html = await fetch_text(LAN_BASE + path, params={param: term},
                                headers=BROWSER_HEADERS, retries=1, timeout=6.0)
        if not BOOK_LINK_RE.search(html):
            raise ApiError("страница без ссылок на книги")
        return path, param, html

    if _lan_combo:
        try:
            _, _, html = await probe(*_lan_combo)
            return html, True
        except ApiError:
            _lan_combo = None

    try:
        path, param, html = await _first_ok([
            probe(p, q) for p in LAN_SEARCH_PATHS for q in LAN_QUERY_PARAMS])
        _lan_combo = (path, param)
        return html, True
    except ApiError:
        pass

    html = await fetch_text(LAN_SEARCH_URL, headers=BROWSER_HEADERS, retries=1, timeout=6.0)
    if BOOK_LINK_RE.search(html):
        return html, False
    raise ApiError("каталог открылся, но ссылок на книги нет (вероятно, JS-рендеринг)")


async def get_books_html(term: str = LAN_TERM) -> str:
    html, _ = await fetch_books(term)
    return html

async def get_openlibrary(term: str = LAN_TERM) -> dict:
    """Open Library: открытый поиск книг, без ключа. Реальные страницы: /works/OL…W"""
    return await fetch_json(OPENLIBRARY_URL, params={
        "q": term, "limit": 12,
        "fields": "key,title,author_name,first_publish_year"}, retries=2, timeout=6.0)