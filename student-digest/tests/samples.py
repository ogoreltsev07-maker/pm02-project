WEATHER_RAW = {"current": {"time": "2026-12-16T04:45", "temperature_2m": -8.2,
                           "wind_speed_10m": 11.3, "weather_code": 71}}

PLACES_RAW = {"elements": [
    {"type": "node", "lat": 55.79, "lon": 49.11, "tags": {"name": "Научная библиотека КФУ",
     "amenity": "library", "addr:street": "Кремлёвская", "addr:housenumber": "18"}},
    {"type": "node", "lat": 55.80, "lon": 49.12, "tags": {"name": "Кафе у дома", "amenity": "cafe"}},
    {"type": "node", "lat": 55.81, "lon": 49.13, "tags": {"amenity": "cafe"}},
    {"type": "way", "center": {"lat": 55.795, "lon": 49.115},
     "tags": {"name": "Библиотека КФУ, корпус 2", "amenity": "library"}},
]}

LAN_HTML = """
<html><body><ul>
<li><a href="/book/123456">Основы программирования на Python</a>
    <span>Иванов И.И.</span><span>2023</span></li>
<li><a href="https://e.lanbook.com/book/987654">Базы данных</a>
    <div>Петров П.П., 2022</div></li>
<li><a href="/book/123456">дубль ссылки</a></li>
<li><a href="/about">О библиотеке</a></li>
</ul></body></html>
"""

GEOCODE_RAW = {"results": [{"name": "Казань", "latitude": 55.7963, "longitude": 49.1088,
                            "country": "Россия", "admin1": "Татарстан"}]}
REVERSE_RAW = {"address": {"city": "Казань", "state": "Татарстан", "country": "Россия"}}

OL_RAW = {"docs": [
    {"key": "/works/OL111W", "title": "Основы Python", "author_name": ["Иванов И.И."],
     "first_publish_year": 2023},
    {"key": "/works/OL222W", "title": "Базы данных", "author_name": ["Петров П.П."],
     "first_publish_year": 2022},
    {"key": "/works/OL333W", "title": "Без названия автора"},
]}