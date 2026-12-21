import asyncio
import httpx
import respx

from app import main
from app.clients import WEATHER_URL, OVERPASS_URL, LAN_SEARCH_URL, GEOCODE_URL
from tests.samples import WEATHER_RAW, PLACES_RAW, LAN_HTML, GEOCODE_RAW


def get(path: str):
    async def _get():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            return await c.get(path)
    return asyncio.run(_get())


def _mock_all_ok():
    respx.route(method="GET", url__startswith=WEATHER_URL).mock(return_value=httpx.Response(200, json=WEATHER_RAW))
    respx.route(method="POST", url__startswith=OVERPASS_URL).mock(return_value=httpx.Response(200, json=PLACES_RAW))
    respx.route(method="GET", url__startswith=LAN_SEARCH_URL).mock(return_value=httpx.Response(200, text=LAN_HTML))


def test_digest_200():
    with respx.mock:
        _mock_all_ok()
        r = get("/api/digest")
    assert r.status_code == 200
    b = r.json()
    assert b["location"]["name"] == "Казань"
    assert b["books"][0]["url"].startswith("https://e.lanbook.com/book/")


def test_digest_with_city():
    with respx.mock:
        _mock_all_ok()
        respx.route(method="GET", url__startswith=GEOCODE_URL).mock(
            return_value=httpx.Response(200, json=GEOCODE_RAW))
        r = get("/api/digest?city=Казань")
    assert r.status_code == 200 and r.json()["location"]["name"] == "Казань"


def test_digest_404_unknown_city():
    with respx.mock:
        respx.route(method="GET", url__startswith=GEOCODE_URL).mock(
            return_value=httpx.Response(200, json={"results": []}))
        r = get("/api/digest?city=Ыыыы")
    assert r.status_code == 404


def test_digest_422_bad_coords():
    assert get("/api/digest?lat=999&lon=49").status_code == 422
    assert get("/api/digest?lat=55").status_code == 422


def test_digest_503_all_down():
    with respx.mock:
        respx.route(method="GET", url__startswith=WEATHER_URL).mock(return_value=httpx.Response(500))
        respx.route(method="POST", url__startswith=OVERPASS_URL).mock(return_value=httpx.Response(500))
        respx.route(method="GET", url__startswith=LAN_SEARCH_URL).mock(return_value=httpx.Response(500))
        r = get("/api/digest")
    assert r.status_code == 503


def test_health():
    assert get("/health").json() == {"status": "ok"}


def test_index_page():
    r = get("/")
    assert r.status_code == 200 and "Дайджест студента" in r.text