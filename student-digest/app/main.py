"""Точка входа: FastAPI-приложение — API /api/digest и веб-интерфейс на /."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .processing import TTLCache, build_digest

app = FastAPI(title="Дайджест студента", version="1.1.0")

# учебный проект: разрешаем запросы с любого локального источника (в т.ч. file://)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

cache = TTLCache(ttl=600)  # 10 минут

@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(Path(__file__).parent / "static" / "index.html")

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