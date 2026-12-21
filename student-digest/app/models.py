from pydantic import BaseModel


class Location(BaseModel):
    name: str
    lat: float
    lon: float
    country: str = ""
    region: str = ""


class Weather(BaseModel):
    temperature: float
    wind_speed: float
    description: str
    time: str


class Place(BaseModel):
    name: str
    category: str
    lat: float
    lon: float
    address: str | None = None


class Book(BaseModel):
    title: str
    author: str
    year: str
    url: str          # реальная страница книги в ЭБС «Лань»


class SourceStatus(BaseModel):
    weather: str      # ok | stale | error
    places: str
    books: str


class Digest(BaseModel):
    generated_at: str
    location: Location
    weather: Weather | None = None
    places: list[Place] = []
    books: list[Book] = []
    sources: SourceStatus