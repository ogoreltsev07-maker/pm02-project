"""Нормализация, парсинг каталога, TTL-кэш и сборка дайджеста."""
import json, time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .clients import ApiError, get_weather, get_places, get_books_html, LAN_SEARCH_URL
from .models import Weather, Place, Book, Digest, SourceStatus

WMO = {0: "ясно", 1: "преимущественно ясно", 2: "переменная облачность",
       3: "пасмурно", 45: "туман", 51: "морось", 61: "небольшой дождь",
       63: "дождь", 65: "сильный дождь", 71: "небольшой снег", 73: "снег",
       75: "сильный снег", 80: "ливень", 85: "снегопад", 95: "гроза"}

AMENITY_RU = {"library": "библиотека", "cafe": "кафе", "fast_food": "фастфуд"}

# ЗАГЛУШКИ: уточни селекторы карточек каталога Лань через DevTools (F12)
LAN_SEL = {"item": "div.book-card", "title": ".book-card__title",
           "author": ".book-card__author", "year": ".book-card__year", "link": "a"}

def normalize_weather(raw: dict) -> Weather:
    cur = raw["current"]
    return Weather(temperature=round(cur["temperature_2m"], 1),
                   wind_speed=round(cur["wind_speed_10m"], 1),
                   description=WMO.get(cur["weather_code"], "неизвестно"),
                   time=cur["time"])

def normalize_places(raw: dict) -> list[Place]:
    places = []
    for el in raw.get("elements", []):
        tags = el.get("tags", {})
        if not tags.get("name"):
            continue
        addr = ", ".join(filter(None, [tags.get("addr:street"), tags.get("addr:housenumber")]))
        places.append(Place(name=tags["name"],
                            category=AMENITY_RU.get(tags.get("amenity"), "место"),
                            lat=el["lat"], lon=el["lon"], address=addr or None))
    return places

def parse_books(html: str) -> list[Book]:
    soup = BeautifulSoup(html, "html.parser")
    books = []
    for card in soup.select(LAN_SEL["item"]):
        title = card.select_one(LAN_SEL["title"])
        if not title:
            continue
        author = card.select_one(LAN_SEL["author"])
        year = card.select_one(LAN_SEL["year"])
        link = card.select_one(LAN_SEL["link"])
        books.append(Book(title=title.get_text(strip=True),
                          author=author.get_text(strip=True) if author else "не указан",
                          year=year.get_text(strip=True) if year else "",
                          url=urljoin(LAN_SEARCH_URL, link["href"])
                          if link and link.get("href") else LAN_SEARCH_URL))
    return books

def load_books_mock() -> list[Book]:
    path = Path(__file__).parent / "data" / "books_mock.json"
    return [Book(**x) for x in json.loads(path.read_text(encoding="utf-8"))]

class TTLCache:
    def __init__(self, ttl: float = 600):
        self.ttl = ttl
        self._data: dict = {}

    def get(self, key):
        item = self._data.get(key)
        if item and time.monotonic() - item[1] <= self.ttl:
            return item[0]
        return None

    def get_stale(self, key):          # fallback: просроченные данные
        item = self._data.get(key)
        return item[0] if item else None

    def set(self, key, value):
        self._data[key] = (value, time.monotonic())

async def _get_source(cache, key, produce, fallback=None):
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
        if fallback is not None:
            try:
                return fallback(), "mock"
            except (OSError, ValueError):
                pass
        return None, "error"

async def _weather():
    return normalize_weather(await get_weather())

async def _places():
    return normalize_places(await get_places())

async def _books():
    return parse_books(await get_books_html())

async def build_digest(cache: TTLCache) -> Digest:
    weather, w = await _get_source(cache, "weather", _weather)
    places, p = await _get_source(cache, "places", _places)
    books, b = await _get_source(cache, "books", _books, fallback=load_books_mock)
    return Digest(generated_at=datetime.now().isoformat(timespec="seconds"),
                  weather=weather, places=places or [], books=books or [],
                  sources=SourceStatus(weather=w, places=p, books=b))