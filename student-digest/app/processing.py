"""Нормализация, парсинг реального каталога, TTL-кэш и сборка дайджеста. Mock-данных нет."""
import re, time
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .clients import (ApiError, BOOK_LINK_RE, DEFAULT_CITY, LAN_BASE, LAN_TERM,
                      geocode_city, reverse_city, get_weather, get_places, fetch_books)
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
    """Ищем реальные ссылки на страницы книг (/book/<id>) — устойчиво к смене вёрстки."""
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
                          year=year.group(0) if year else "",
                          url=url))
        if len(books) >= limit:
            break
    return books


class TTLCache:
    def __init__(self, ttl: float = 600):
        self.ttl = ttl
        self._data: dict = {}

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


async def resolve_location(city: str | None = None,
                           lat: float | None = None, lon: float | None = None) -> Location:
    if lat is not None and lon is not None:
        try:
            return Location(**await reverse_city(lat, lon))
        except ApiError:
            return Location(name="Ваше местоположение", lat=lat, lon=lon)
    if city:
        return Location(**await geocode_city(city))
    return Location(**DEFAULT_CITY)


async def _get_source(cache, key, produce):
    cached = cache.get(key)
    if cached is not None:
        return cached, "ok"
    try:
        value = await produce()
        if not value:
            raise ValueError("пустой результат")
        cache.set(key, value)
        return value, "ok"
    except (ApiError, KeyError, ValueError, TypeError):
        stale = cache.get_stale(key)
        if stale is not None:
            return stale, "stale"
        return None, "error"


async def build_digest(cache: TTLCache, location: Location,
                       radius: int = 1500, term: str = LAN_TERM) -> Digest:
    geo = f"{location.lat:.3f},{location.lon:.3f}"

    async def _weather():
        return normalize_weather(await get_weather(location.lat, location.lon))

    async def _places():
        return normalize_places(await get_places(location.lat, location.lon, radius))

    async def _books():
        html, is_search = await fetch_books(term)
        books = parse_books(html)
        if not is_search and term:
            t = term.lower()
            matched = [b for b in books if t in b.title.lower() or t in b.author.lower()]
            return matched or books      # реальный список каталога, если поиск не сработал
        return books

    weather, w = await _get_source(cache, f"weather:{geo}", _weather)
    places, p = await _get_source(cache, f"places:{geo}:{radius}", _places)
    books, b = await _get_source(cache, f"books:{term}", _books)

    return Digest(generated_at=datetime.now().isoformat(timespec="seconds"),
                  location=location, weather=weather,
                  places=places or [], books=books or [],
                  sources=SourceStatus(weather=w, places=p, books=b))