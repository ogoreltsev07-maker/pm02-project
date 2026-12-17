"""Точка входа: FastAPI-приложение с эндпоинтом /api/digest."""
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from .processing import TTLCache, build_digest

app = FastAPI(title="Дайджест студента", version="1.0.0")
cache = TTLCache(ttl=600)  # 10 минут

@app.get("/api/digest")
async def digest():
    d = await build_digest(cache)
    if all(s == "error" for s in (d.sources.weather, d.sources.places, d.sources.books)):
        return JSONResponse(status_code=503,
                            content=d.model_dump() if hasattr(d, "model_dump") else d.dict())
    return d

@app.get("/health")
async def health():
    return {"status": "ok"}