import asyncio
import httpx
import respx

from app.clients import (WEATHER_URL, GEOCODE_URL, REVERSE_URL, OVERPASS_MIRRORS,
                         ApiError, fetch_json)
from app.models import Location
from app.processing import (TTLCache, normalize_weather, normalize_places, parse_books,
                            build_digest, resolve_location)
from tests.samples import WEATHER_RAW, PLACES_RAW, LAN_HTML, GEOCODE_RAW, REVERSE_RAW

KZN = Location(name="Казань", lat=55.7963, lon=49.1088)
MSK = Location(name="Москва", lat=55.7558, lon=37.6173)


def _mock_all_ok():
    return {
        "weather": respx.route(method="GET", url__startswith=WEATHER_URL).mock(
            return_value=httpx.Response(200, json=WEATHER_RAW)),
        "places": respx.route(method="POST", url__regex=r"/api/interpreter").mock(
            return_value=httpx.Response(200, json=PLACES_RAW)),
        "books": respx.route(method="GET", url__regex=r"e\.lanbook\.com").mock(
            return_value=httpx.Response(200, text=LAN_HTML)),
    }


def test_normalize_weather():
    w = normalize_weather(WEATHER_RAW)
    assert w.temperature == -8.2 and w.description == "небольшой снег"


def test_normalize_places():
    p = normalize_places(PLACES_RAW)
    assert len(p) == 3                                   # безымянный отфильтрован, way учтён
    assert p[0].address == "Кремлёвская, 18"
    assert p[2].lat == 55.795 and p[2].name == "Библиотека КФУ, корпус 2"


def test_parse_books_real_links():
    books = parse_books(LAN_HTML)
    assert len(books) == 2
    assert books[0].url == "https://e.lanbook.com/book/123456"
    assert books[1].url == "https://e.lanbook.com/book/987654"
    assert books[0].author == "Иванов И.И." and books[0].year == "2023"


def test_parse_books_empty():
    assert parse_books("<html><a href='/about'>О нас</a></html>") == []


def test_cache_ttl_and_stale():
    c = TTLCache(ttl=0); c.set("k", "v")
    assert c.get("k") is None and c.get_stale("k") == "v"


def test_retry_then_success():
    with respx.mock:
        route = respx.get("https://x.test").mock(side_effect=[
            httpx.ConnectTimeout("t"), httpx.Response(200, json={"a": 1})])
        assert asyncio.run(fetch_json("https://x.test")) == {"a": 1}
        assert route.call_count == 2


def test_invalid_json():
    with respx.mock:
        respx.get("https://x.test").mock(return_value=httpx.Response(200, text="oops"))
        try:
            asyncio.run(fetch_json("https://x.test", retries=1)); assert False
        except ApiError:
            pass


def test_aggregator_ok():
    with respx.mock:
        _mock_all_ok()
        d = asyncio.run(build_digest(TTLCache(), KZN))
    assert d.weather and len(d.places) == 3 and len(d.books) == 2
    assert d.sources.weather == d.sources.places == d.sources.books == "ok"


def test_books_error_no_mock():
    with respx.mock:
        routes = _mock_all_ok()
        routes["books"].mock(return_value=httpx.Response(500))
        d = asyncio.run(build_digest(TTLCache(), KZN))
    assert d.books == [] and d.sources.books == "error"


def test_weather_stale_fallback():
    c = TTLCache(ttl=0); c.set("weather:55.796,49.109", normalize_weather(WEATHER_RAW))
    with respx.mock:
        routes = _mock_all_ok()
        routes["weather"].mock(return_value=httpx.Response(500))
        d = asyncio.run(build_digest(c, KZN))
    assert d.weather.temperature == -8.2 and d.sources.weather == "stale"


def test_all_sources_error():
    with respx.mock:
        respx.route(method="GET", url__startswith=WEATHER_URL).mock(return_value=httpx.Response(500))
        respx.route(method="POST", url__regex=r"/api/interpreter").mock(return_value=httpx.Response(500))
        respx.route(method="GET", url__regex=r"e\.lanbook\.com").mock(return_value=httpx.Response(500))
        d = asyncio.run(build_digest(TTLCache(), KZN))
    assert d.weather is None and d.places == [] and d.books == []


def test_cache_is_per_city():
    with respx.mock:
        routes = _mock_all_ok()
        c = TTLCache()
        asyncio.run(build_digest(c, KZN))
        asyncio.run(build_digest(c, MSK))
        asyncio.run(build_digest(c, KZN))
        assert routes["weather"].call_count == 2


def test_overpass_mirror_fallback():
    with respx.mock:
        respx.route(method="GET", url__startswith=WEATHER_URL).mock(return_value=httpx.Response(200, json=WEATHER_RAW))
        respx.route(method="GET", url__regex=r"e\.lanbook\.com").mock(return_value=httpx.Response(200, text=LAN_HTML))
        respx.post(OVERPASS_MIRRORS[0]).mock(return_value=httpx.Response(504))
        second = respx.post(OVERPASS_MIRRORS[1]).mock(return_value=httpx.Response(200, json=PLACES_RAW))
        d = asyncio.run(build_digest(TTLCache(), KZN))
    assert second.called and d.sources.places == "ok" and len(d.places) == 3


def test_lan_param_fallback():
    def handler(request):
        if request.url.params.get("q") == "программирование":
            return httpx.Response(200, text=LAN_HTML)
        return httpx.Response(200, text="<html>пустая выдача</html>")
    with respx.mock:
        routes = _mock_all_ok()
        routes["books"].mock(side_effect=handler)
        d = asyncio.run(build_digest(TTLCache(), KZN))
    assert len(d.books) == 2 and d.sources.books == "ok"


def test_resolve_location_by_city():
    with respx.mock:
        respx.route(method="GET", url__startswith=GEOCODE_URL).mock(
            return_value=httpx.Response(200, json=GEOCODE_RAW))
        loc = asyncio.run(resolve_location(city="Казань"))
    assert loc.name == "Казань" and loc.lat == 55.7963 and loc.region == "Татарстан"


def test_resolve_location_by_coords():
    with respx.mock:
        respx.route(method="GET", url__startswith=REVERSE_URL).mock(
            return_value=httpx.Response(200, json=REVERSE_RAW))
        loc = asyncio.run(resolve_location(lat=55.8, lon=49.1))
    assert loc.name == "Казань"


def test_resolve_unknown_city():
    with respx.mock:
        respx.route(method="GET", url__startswith=GEOCODE_URL).mock(
            return_value=httpx.Response(200, json={"results": []}))
        try:
            asyncio.run(resolve_location(city="Ыыыы")); assert False
        except ApiError:
            pass