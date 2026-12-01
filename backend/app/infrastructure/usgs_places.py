"""Local place lookup using Natural Earth v5.1.2 public-domain datasets.

The bundled data retains names and geometry from the 1:50m Admin 0 Countries
and 1:10m Populated Places layers. Country matching uses land polygons.
"""
from __future__ import annotations

import gzip
import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

Point = tuple[float, float]
Ring = list[Point]
Polygon = list[Ring]
Bounds = tuple[float, float, float, float]


class PlaceError(ValueError):
    pass


def normalize_place(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )))


def _inside(point: Point, ring: Ring) -> bool:
    x, y = point
    inside = False
    x1, y1 = ring[-1]
    for x2, y2 in ring:
        if (y1 > y) != (y2 > y) and x < x1 + (x2 - x1) * (y - y1) / (y2 - y1):
            inside = not inside
        x1, y1 = x2, y2
    return inside


@dataclass(frozen=True, slots=True)
class Country:
    label: str
    polygons: list[Polygon]
    polygon_bounds: list[Bounds]
    search_bounds: Bounds

    @classmethod
    def build(cls, label: str, polygons: list[Polygon]) -> Country:
        bounds = []
        for exterior, *_ in polygons:
            x, y = zip(*exterior, strict=True)
            bounds.append((min(x), min(y), max(x), max(y)))
        west = min(box[0] for box in bounds)
        east = max(box[2] for box in bounds)
        if east - west > 180:
            longitudes = [x % 360 for polygon in polygons for x, _ in polygon[0]]
            wrapped_west, wrapped_east = min(longitudes), max(longitudes)
            if wrapped_east - wrapped_west < east - west:
                west, east = wrapped_west, wrapped_east
        return cls(label, polygons, bounds, (
            west, min(box[1] for box in bounds), east, max(box[3] for box in bounds),
        ))

    def contains(self, longitude: float, latitude: float) -> bool:
        point = longitude, latitude
        return any(
            west <= longitude <= east and south <= latitude <= north
            and _inside(point, polygon[0])
            and not any(_inside(point, ring) for ring in polygon[1:])
            for (west, south, east, north), polygon in zip(
                self.polygon_bounds, self.polygons, strict=True,
            )
        )


@dataclass(frozen=True, slots=True)
class City:
    label: str
    country: str
    region: str
    longitude: float
    latitude: float


@dataclass(slots=True)
class Places:
    countries: dict[str, tuple[str, list[Polygon]]]
    country_names: dict[str, set[str]]
    city_names: dict[str, list[City]]


@lru_cache(maxsize=1)
def _places() -> Places:
    file = Path(__file__).resolve().parent.parent / "data" / "usgs-places.json.gz"
    with gzip.open(file, "rt", encoding="utf-8") as stream:
        countries, cities = json.load(stream)
    entries = Places({}, {}, {})
    for code, (label, names, polygons) in countries.items():
        entries.countries[code] = (label, polygons)
        for alias in {normalize_place(name) for name in [code, label, *names]}:
            entries.country_names.setdefault(alias, set()).add(code)
    for alias, code in {"ee uu": "USA", "estados unidos": "USA", "republica checa": "CZE"}.items():
        entries.country_names[alias] = {code}
    for label, names, country, region, x, y in cities:
        city = City(label, country, region, x, y)
        for alias in {normalize_place(name) for name in [label, *names]}:
            entries.city_names.setdefault(alias, []).append(city)
    return entries


def resolve_place(place: str, qualifier: str | None = None) -> Country | City:
    entries = _places()
    if "," in place and qualifier is None:
        place, qualifier = (part.strip() for part in place.split(",", 1))
    name = normalize_place(place)
    codes = entries.country_names.get(name, set())
    if not qualifier and len(codes) == 1:
        return Country.build(*entries.countries[next(iter(codes))])
    candidates = entries.city_names.get(name, [])
    if qualifier:
        region = normalize_place(qualifier)
        country_codes = entries.country_names.get(region, set())
        candidates = [candidate for candidate in candidates if candidate.country in country_codes
                      or normalize_place(candidate.region) == region]
    if len(candidates) == 1:
        city = candidates[0]
        country = entries.countries.get(city.country, (city.country, []))[0]
        return City(f"{city.label}, {country}", city.country, city.region,
                    city.longitude, city.latitude)
    if candidates or len(codes) > 1:
        raise PlaceError(f"«{place}» coincide con varios lugares. Indica el país o coordenadas.")
    raise PlaceError(f"No encontré «{place}» en el mapa. Usa una ciudad cercana o coordenadas.")
