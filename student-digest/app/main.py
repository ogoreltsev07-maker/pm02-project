"""FastAPI: веб-интерфейс на / и API /api/digest с выбором города."""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .clients import ApiError, LAN_TERM
from .processing import TTLCache, build_digest, resolve_location

app = FastAPI(title="Дайджест студента", version="1.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
cache = TTLCache(ttl=600)


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/api/digest")
async def digest(city: str | None = None, lat: float | None = None, lon: float | None = None,
                 radius: int = 1500, q: str = LAN_TERM):
    if lat is not None and not -90 <= lat <= 90:
        raise HTTPException(422, "широта вне диапазона -90..90")
    if lon is not None and not -180 <= lon <= 180:
        raise HTTPException(422, "долгота вне диапазона -180..180")
    if (lat is None) != (lon is None):
        raise HTTPException(422, "lat и lon передаются вместе")
    try:
        location = await resolve_location(city, lat, lon)
    except ApiError as e:
        raise HTTPException(404, str(e))

    d = await build_digest(cache, location, radius=max(100, min(radius, 5000)), term=q.strip() or LAN_TERM)
    if all(s == "error" for s in (d.sources.weather, d.sources.places, d.sources.books)):
        return JSONResponse(status_code=503,
                            content=d.model_dump() if hasattr(d, "model_dump") else d.dict())
    return d


@app.get("/health")
async def health():
    return {"status": "ok"}