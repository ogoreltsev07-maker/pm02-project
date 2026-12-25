import logging
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .clients import ApiError, LAN_TERM, close_client
from .models import Location
from .processing import TTLCache, build_digest, resolve_location

cache = TTLCache(ttl=600, negative_ttl=30)
loc_cache = TTLCache(ttl=86400)          # города меняются редко — кэшируем на сутки


@asynccontextmanager
async def lifespan(app: FastAPI):
    async def warmup():
        try:
            loc = Location(name="Казань", lat=55.7963, lon=49.1088)
            await build_digest(cache, loc)
        except Exception:
            pass
    task = asyncio.create_task(warmup())   # прогрев в фоне, старт не блокирует
    yield
    task.cancel()
    await close_client()


app = FastAPI(title="Дайджест студента", version="1.4.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


async def _resolve_cached(city, lat, lon) -> Location:
    key = f"loc:{city or ''}:{lat}:{lon}"
    hit = loc_cache.get(key)
    if hit is not None:
        return hit
    loc = await asyncio.wait_for(resolve_location(city, lat, lon), timeout=6.0)
    loc_cache.set(key, loc)
    return loc


@app.get("/api/digest")
async def digest(city: str | None = None, lat: float | None = None, lon: float | None = None,
                 radius: int = 2000, q: str = LAN_TERM, refresh: bool = False):
    if lat is not None and not -90 <= lat <= 90:
        raise HTTPException(422, "широта вне диапазона -90..90")
    if lon is not None and not -180 <= lon <= 180:
        raise HTTPException(422, "долгота вне диапазона -180..180")
    if (lat is None) != (lon is None):
        raise HTTPException(422, "lat и lon передаются вместе")
    try:
        location = await _resolve_cached(city, lat, lon)
    except asyncio.TimeoutError:
        raise HTTPException(504, "геокодинг не ответил вовремя")
    except ApiError as e:
        raise HTTPException(404, str(e))

    d = await build_digest(cache, location, radius=max(100, min(radius, 3000)),
                           term=q.strip() or LAN_TERM, force=refresh)
    if all(s == "error" for s in (d.sources.weather, d.sources.places, d.sources.books)):
        return JSONResponse(status_code=503,
                            content=d.model_dump() if hasattr(d, "model_dump") else d.dict())
    return d


@app.get("/health")
async def health():
    return {"status": "ok"}