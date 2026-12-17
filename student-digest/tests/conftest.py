import pytest
from app import main
from app.processing import TTLCache

@pytest.fixture(autouse=True)
def fresh_app_cache(monkeypatch):
    """Свежий кэш для каждого теста эндпоинта."""
    monkeypatch.setattr(main, "cache", TTLCache(ttl=600))