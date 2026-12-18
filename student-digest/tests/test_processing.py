import asyncio
import httpx
import respx

from app import processing
from app.clients import WEATHER_URL, OVERPASS_URL, LAN_SEARCH_URL, ApiError, fetch_json
from app.processing import (TTLCache, normalize_weather, normalize_places,
                            parse_books, build_digest)
from tests.samples import WEATHER_RAW, PLACES_RAW, LAN_HTML

def _mock_all_ok():
    """Моки всех трёх источников; возвращает маршруты для перенастройки."""
    return {
        "weather": respx.route(
            method="GET", url__startswith=WEATHER_URL
        ).mock(return_value=httpx.Response(200, json=WEATHER_RAW)),
        "places": respx.route(
            method="POST", url=OVERPASS_URL
        ).mock(return_value=httpx.Response(200, json=PLACES_RAW)),
        "books": respx.route(
            method="GET", url__startswith=LAN_SEARCH_URL
        ).mock(return_value=httpx.Response(200, text=LAN_HTML)),
    }

def test_normalize_weather():
    w = normalize_weather(WEATHER_RAW)
    assert w.temperature == -8.2 and w.description == "небольшой снег"

def test_normalize_places():
    places = normalize_places(PLACES_RAW)
    assert len(places) == 2                      # элемент без имени отфильтрован
    assert places[0].category == "библиотека"
    assert places[0].address == "Кремлёвская, 18"

def test_parse_books():
    books = parse_books(LAN_HTML)
    assert len(books) == 2
    assert books[0].title == "Основы Python"
    assert books[0].url == "https://e.lanbook.com/book/1001"

def test_parse_books_empty():
    assert parse_books("<html></html>") == []    # верстка сменилась -> пустой список

def test_cache_ttl_and_stale():
    c = TTLCache(ttl=0)
    c.set("k", "value")
    assert c.get("k") is None and c.get_stale("k") == "value"

def test_retry_then_success():
    with respx.mock:
        route = respx.get("https://x.test").mock(side_effect=[
            httpx.ConnectTimeout("timeout"), httpx.Response(200, json={"a": 1})])
        assert asyncio.run(fetch_json("https://x.test")) == {"a": 1}
        assert route.call_count == 2

def test_invalid_json_raises_api_error():
    with respx.mock:
        respx.get("https://x.test").mock(return_value=httpx.Response(200, text="oops"))
        try:
            asyncio.run(fetch_json("https://x.test", retries=1))
            assert False
        except ApiError:
            pass

def test_aggregator_ok():
    with respx.mock:
        _mock_all_ok()
        d = asyncio.run(build_digest(TTLCache()))
    assert d.weather and len(d.places) == 2 and len(d.books) == 2
    assert d.sources.weather == d.sources.places == d.sources.books == "ok"

def test_books_fallback_to_mock():
    with respx.mock:
        routes = _mock_all_ok()
        routes["books"].mock(return_value=httpx.Response(500))   # Лань упала
        d = asyncio.run(build_digest(TTLCache()))
    assert d.sources.books == "mock" and len(d.books) == 3       # из books_mock.json

def test_weather_fallback_to_stale():
    c = TTLCache(ttl=0)                          # кэш «протух», API упал
    c.set("weather", normalize_weather(WEATHER_RAW))
    with respx.mock:
        routes = _mock_all_ok()
        routes["weather"].mock(return_value=httpx.Response(500))
        d = asyncio.run(build_digest(c))
    assert d.weather.temperature == -8.2 and d.sources.weather == "stale"

def test_all_sources_error(monkeypatch):
    def broken_mock():
        raise FileNotFoundError
    monkeypatch.setattr(processing, "load_books_mock", broken_mock)
    with respx.mock:
        respx.get(WEATHER_URL).mock(return_value=httpx.Response(500))
        respx.post(OVERPASS_URL).mock(return_value=httpx.Response(500))
        respx.get(LAN_SEARCH_URL).mock(return_value=httpx.Response(500))
        d = asyncio.run(build_digest(TTLCache()))
    assert d.weather is None and d.places == [] and d.books == []
    assert d.sources.weather == d.sources.places == d.sources.books == "error"