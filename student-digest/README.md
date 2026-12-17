# Дайджест студента — учебная практика

**Кейс:** студенческий хакатон MAX, трек «Образовательные решения»
(финал — Kazan Digital Week, 29.10.2026, Казань).
**Модуль:** backend-агрегатор данных для студенческого мини-приложения.

## Источники
1. Погода — Open-Meteo (REST, без ключа)
2. Места у вуза (библиотеки/кафе) — OSM Overpass API (без ключа)
3. Книги — открытые метаданные каталога ЭБС «Лань» (парсинг HTML);
   при недоступности — mock-данные (статус "mock"). Полные тексты не используются.

## Архитектура
clients.py (HTTP, retry) -> processing.py (нормализация/парсинг, TTL-кэш, агрегатор) -> main.py (/api/digest)
Статусы источников: ok | stale (просроченный кэш) | mock | error

## Запуск
    python -m venv .venv
    .venv\Scripts\activate        # Windows
    # source .venv/bin/activate   # Linux/macOS
    pip install -r requirements.txt
    uvicorn app.main:app --reload # http://127.0.0.1:8000/docs

## Тесты (без интернета, источники замокированы)
    python -m pytest tests/ -v

## Docker
    docker build -t student-digest .
    docker run -p 8000:8000 student-digest

## Дневник практики
Записи дней 1–12 в формате «День N/12» (Пары №1–3) — ведутся ниже.