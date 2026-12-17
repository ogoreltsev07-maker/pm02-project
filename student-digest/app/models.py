from pydantic import BaseModel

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
    url: str

class SourceStatus(BaseModel):
    weather: str   # ok | stale | mock | error
    places: str
    books: str

class Digest(BaseModel):
    generated_at: str
    weather: Weather | None = None
    places: list[Place] = []
    books: list[Book] = []
    sources: SourceStatus