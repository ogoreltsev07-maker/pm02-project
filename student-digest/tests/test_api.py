import asyncio
import httpx
import respx

from app import main, processing
from app.clients import WEATHER_URL, OVERPASS_URL, LAN_SEARCH_URL
from tests.samples import WEATHER_RAW, PLACES_RAW, LAN_HTML

def get(path: str):
    """Запрос к приложению без поднятия сервера (ASGI-транспорт)."""
    async def _get():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            return await c.get(path)
    return asyncio.run(_get())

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

def test_digest_200():
    with respx.mock:
        _mock_all_ok()
        r = get("/api/digest")
    assert r.status_code == 200
    body = r.json()
    assert body["weather"]["temperature"] == -8.2
    assert body["places"][0]["name"] == "Научная библиотека КФУ"
    assert body["books"][0]["title"] == "Основы Python"

def test_digest_503_when_all_down(monkeypatch):
    def broken_mock():
        raise FileNotFoundError
    monkeypatch.setattr(processing, "load_books_mock", broken_mock)
    with respx.mock:
        respx.get(WEATHER_URL).mock(return_value=httpx.Response(500))
        respx.post(OVERPASS_URL).mock(return_value=httpx.Response(500))
        respx.get(LAN_SEARCH_URL).mock(return_value=httpx.Response(500))
        r = get("/api/digest")
    assert r.status_code == 503

def test_cache_prevents_second_api_call():
    with respx.mock:
        routes = _mock_all_ok()
        get("/api/digest")
        get("/api/digest")
        assert routes["weather"].call_count == 1   # второй запрос — из кэша

def test_health():
    assert get("/health").json() == {"status": "ok"}

def test_index_page():
    r = get("/")
    assert r.status_code == 200
    assert "Дайджест студента" in r.text