WEATHER_RAW = {"current": {"time": "2026-12-16T04:45", "temperature_2m": -8.2,
                           "wind_speed_10m": 11.3, "weather_code": 71}}

PLACES_RAW = {"elements": [
    {"lat": 55.79, "lon": 49.11, "tags": {"name": "Научная библиотека КФУ",
     "amenity": "library", "addr:street": "Кремлёвская", "addr:housenumber": "18"}},
    {"lat": 55.80, "lon": 49.12, "tags": {"name": "Кафе у дома", "amenity": "cafe"}},
    {"lat": 55.81, "lon": 49.13, "tags": {"amenity": "cafe"}},  # без имени — фильтр
]}

LAN_HTML = """
<html><body>
<div class="book-card">
  <a href="/book/1001"><span class="book-card__title">Основы Python</span></a>
  <span class="book-card__author">Иванов И.И.</span>
  <span class="book-card__year">2023</span>
</div>
<div class="book-card">
  <a href="/book/1002"><span class="book-card__title">Базы данных</span></a>
  <span class="book-card__author">Петров П.П.</span>
  <span class="book-card__year">2022</span>
</div>
</body></html>
"""