import logging
log = logging.getLogger("digest")
import asyncio, re, time
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .clients import (ApiError, BOOK_LINK_RE, BOOKS_SOURCE, DEFAULT_CITY, LAN_BASE, LAN_TERM,
                      geocode_city, reverse_city, get_weather, get_places, fetch_books,
                      get_openlibrary)
from .models import Location, Weather, Place, Book, Digest, SourceStatus

WMO = {0: "ясно", 1: "преимущественно ясно", 2: "переменная облачность",
       3: "пасмурно", 45: "туман", 51: "морось", 61: "небольшой дождь",
       63: "дождь", 65: "сильный дождь", 71: "небольшой снег", 73: "снег",
       75: "сильный снег", 80: "ливень", 85: "снегопад", 95: "гроза"}
AMENITY_RU = {"library": "библиотека", "cafe": "кафе", "fast_food": "фастфуд"}
YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
AUTHOR_RE = re.compile(r"[А-ЯЁ][а-яё]{1,20}\s+[А-ЯЁ]\.\s?[А-ЯЁ]\.")


def normalize_weather(raw: dict) -> Weather:
    cur = raw["current"]
    return Weather(temperature=round(cur["temperature_2m"], 1),
                   wind_speed=round(cur["wind_speed_10m"], 1),
                   description=WMO.get(cur["weather_code"], "неизвестно"),
                   time=cur["time"])


def normalize_places(raw: dict) -> list[Place]:
    places, seen = [], set()
    for el in raw.get("elements", []):
        tags = el.get("tags", {})
        if not tags.get("name"):
            continue
        center = el.get("center") or {}
        lat = el.get("lat", center.get("lat"))
        lon = el.get("lon", center.get("lon"))
        if lat is None or lon is None:
            continue
        key = (tags["name"], round(lat, 4), round(lon, 4))
        if key in seen:
            continue
        seen.add(key)
        addr = ", ".join(filter(None, [tags.get("addr:street"), tags.get("addr:housenumber")]))
        places.append(Place(name=tags["name"],
                            category=AMENITY_RU.get(tags.get("amenity"), "место"),
                            lat=lat, lon=lon, address=addr or None))
    return places


def parse_books(html: str, base: str = LAN_BASE, limit: int = 12) -> list[Book]:
    soup = BeautifulSoup(html, "html.parser")
    books, seen = [], set()
    for a in soup.find_all("a", href=True):
        if not BOOK_LINK_RE.search(a["href"]):
            continue
        url = urljoin(base, a["href"])
        if url in seen:
            continue
        title = a.get_text(" ", strip=True) or (a.get("title") or "").strip()
        if len(title) < 4:
            continue
        parent = a.find_parent(["li", "article", "div", "tr"])
        ctx = parent.get_text(" ", strip=True) if parent else title
        author = AUTHOR_RE.search(ctx)
        year = YEAR_RE.search(ctx)
        if author and author.group(0) in title:
            title = title.replace(author.group(0), "").strip(" ,.-")
        seen.add(url)
        books.append(Book(title=title[:200],
                          author=author.group(0) if author else "не указан",
                          year=year.group(0) if year else "", url=url))
        if len(books) >= limit:
            break
    return books

def normalize_books(raw: dict, limit: int = 12) -> list[Book]:
    """Open Library -> Book. Ссылка ведёт на реальную страницу произведения."""
    books = []
    for doc in raw.get("docs", []):
        key, title = doc.get("key"), (doc.get("title") or "").strip()
        if not key or len(title) < 3:
            continue
        authors = doc.get("author_name") or []
        year = doc.get("first_publish_year")
        books.append(Book(title=title[:200],
                          author=authors[0] if authors else "не указан",
                          year=str(year) if year else "",
                          url="https://openlibrary.org" + key))
        if len(books) >= limit:
            break
    return books


class TTLCache:
    """Кэш значений + короткий кэш ошибок, чтобы мёртвый источник не тормозил каждый запрос."""

    def __init__(self, ttl: float = 600, negative_ttl: float = 30):
        self.ttl = ttl
        self.negative_ttl = negative_ttl
        self._data: dict = {}
        self._errors: dict = {}

    def get(self, key):
        item = self._data.get(key)
        if item and time.monotonic() - item[1] <= self.ttl:
            return item[0]
        return None

    def get_stale(self, key):
        item = self._data.get(key)
        return item[0] if item else None

    def set(self, key, value):
        self._data[key] = (value, time.monotonic())
        self._errors.pop(key, None)

    def set_error(self, key):
        self._errors[key] = time.monotonic()

    def is_failed(self, key):
        t = self._errors.get(key)
        return t is not None and time.monotonic() - t < self.negative_ttl


_bg: dict[str, asyncio.Task] = {}


def _spawn_refresh(key, produce, cache, deadline):
    """Фоновое обновление просроченных данных — ответ пользователю не ждёт его."""
    if key in _bg and not _bg[key].done():
        return

    async def run():
        try:
            value = await asyncio.wait_for(produce(), timeout=deadline)
            if value:
                cache.set(key, value)
            else:
                cache.set_error(key)
        except Exception:
            cache.set_error(key)
        finally:
            _bg.pop(key, None)

    _bg[key] = asyncio.create_task(run())


async def resolve_location(city=None, lat=None, lon=None) -> Location:
    if lat is not None and lon is not None:
        try:
            return Location(**await reverse_city(lat, lon))
        except ApiError:
            return Location(name="Ваше местоположение", lat=lat, lon=lon)
    if city:
        return Location(**await geocode_city(city))
    return Location(**DEFAULT_CITY)


async def _get_source(cache, key, produce, deadline=8.0, force=False):
    fresh = cache.get(key)
    if fresh is not None and not force:
        return fresh, "ok"

    stale = cache.get_stale(key)
    if stale is not None and not force:
        _spawn_refresh(key, produce, cache, deadline)   # мгновенный ответ + обновление в фоне
        return stale, "stale"

    if cache.is_failed(key) and not force:
        return None, "error"

    try:
        value = await asyncio.wait_for(produce(), timeout=deadline)
        if not value:
            raise ValueError("пустой результат")
        cache.set(key, value)
        return value, "ok"
    except (asyncio.TimeoutError, ApiError, KeyError, ValueError, TypeError) as e:
        log.warning("источник %s недоступен: %s", key, e)
        cache.set_error(key)
        if stale is not None:
            return stale, "stale"
        return None, "error"


async def build_digest(cache: TTLCache, location: Location,
                       radius: int = 2000, term: str = LAN_TERM, force: bool = False) -> Digest:
    geo = f"{location.lat:.3f},{location.lon:.3f}"

    async def _weather():
        return normalize_weather(await get_weather(location.lat, location.lon))

    async def _places():
        return normalize_places(await get_places(location.lat, location.lon, radius))

    async def _books():
        if BOOKS_SOURCE == "lan":
            html, is_search = await fetch_books(term)
            books = parse_books(html)
            if not is_search and term:
                t = term.lower()
                matched = [b for b in books if t in b.title.lower() or t in b.author.lower()]
                return matched or books
            return books
        return normalize_books(await get_openlibrary(term))

    # три источника — параллельно, общее время = максимум, а не сумма
    (weather, w), (places, p), (books, b) = await asyncio.gather(
        _get_source(cache, f"weather:{geo}", _weather, deadline=6.0, force=force),
        _get_source(cache, f"places:{geo}:{radius}", _places, deadline=28.0, force=force),
        _get_source(cache, f"books:{term}", _books, deadline=8.0, force=force),
    )

    return Digest(generated_at=datetime.now().isoformat(timespec="seconds"),
                  location=location, weather=weather,
                  places=places or [], books=books or [],
                  sources=SourceStatus(weather=w, places=p, books=b))