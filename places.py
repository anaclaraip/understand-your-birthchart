"""
places.py — finding a birthplace and its time zone.

Two separate questions, answered by two separate tools:

1. "Where is Recife?" is answered from our own atlas, data/places.sqlite:
   every place on Earth with 500+ inhabitants (about 240,000) from GeoNames,
   built by tools/build_places_db.py. It works offline, has no rate limits,
   and finds places by any Latin-script name (Lisboa, Muenchen, Sao Paulo).
   Only if the atlas finds nothing (a tiny hamlet), or hasn't been built, do
   we ask free online geocoders:
     - Open-Meteo (GeoNames data), then
     - Photon (OpenStreetMap data), better at half-typed and accented names.
   Answers are cached in memory, and the browser only ever talks to our
   server, never to them.

2. "Which clock did Recife use on 3 March 1987?" is answered locally:
   `timezonefinder` maps coordinates to an IANA zone name (offline, no rate
   limits), and `zoneinfo` + `tzdata` know every historical rule change and
   daylight-saving period for that zone. We deliberately do not trust a
   geocoder's time zone field, so the zone logic is identical for searched
   places and hand-typed coordinates.
"""

import json
import sqlite3
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from pathlib import Path

from timezonefinder import TimezoneFinder

USER_AGENT = "BirthChartExplorer/0.1 (natal chart learning tool)"
TIMEOUT_SECONDS = 5
CACHE_SIZE = 500
CACHE_TTL_SECONDS = 24 * 3600
ENOUGH_RESULTS = 3
ATLAS = Path(__file__).resolve().parent / "data" / "places.sqlite"

_timezone_finder = TimezoneFinder()
_cache = OrderedDict()


class PlaceSearchError(RuntimeError):
    """Every geocoding provider failed. The user can still type coordinates."""


# --------------------------------------------------------------------------
# Time zone from coordinates
# --------------------------------------------------------------------------

def timezone_for(latitude, longitude):
    """IANA zone for a point, e.g. 'America/Recife'. Open sea gets 'Etc/GMT+2' style."""
    zone = _timezone_finder.timezone_at(lat=latitude, lng=longitude)
    if zone is None:
        zone = _timezone_finder.closest_timezone_at(lat=latitude, lng=longitude)
    return zone or "UTC"


# --------------------------------------------------------------------------
# Providers
# --------------------------------------------------------------------------

def _fetch_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response)


def _search_open_meteo(name, limit):
    query = urllib.parse.urlencode({"name": name, "count": limit, "language": "en", "format": "json"})
    data = _fetch_json(f"https://geocoding-api.open-meteo.com/v1/search?{query}")
    return [
        {
            "name": item["name"],
            "region": item.get("admin1") or "",
            "country": item.get("country") or "",
            "country_code": item.get("country_code") or "",
            "latitude": round(item["latitude"], 4),
            "longitude": round(item["longitude"], 4),
            "population": item.get("population") or 0,
            "source": "open-meteo",
        }
        for item in data.get("results", [])
    ]


def _search_photon(name, limit):
    query = urllib.parse.urlencode({"q": name, "limit": limit, "lang": "en"})
    # Photon returns streets and shops too; keep only settlements.
    url = (f"https://photon.komoot.io/api/?{query}"
           "&osm_tag=place:city&osm_tag=place:town&osm_tag=place:village"
           "&osm_tag=place:hamlet&osm_tag=place:municipality")
    data = _fetch_json(url)
    results = []
    for feature in data.get("features", []):
        properties = feature.get("properties", {})
        lon, lat = feature["geometry"]["coordinates"]
        results.append({
            "name": properties.get("name", ""),
            "region": properties.get("state") or properties.get("county") or "",
            "country": properties.get("country") or "",
            "country_code": (properties.get("countrycode") or "").upper(),
            "latitude": round(lat, 4),
            "longitude": round(lon, 4),
            "population": 0,
            "source": "photon",
        })
    return [r for r in results if r["name"]]


# --------------------------------------------------------------------------
# Search
# --------------------------------------------------------------------------

def _fold(text):
    """Lower-case and strip accents, so 'Sao Paulo' matches 'São Paulo'.
    Must match fold() in tools/build_places_db.py, which built the atlas keys."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.casefold().replace("ß", "ss").split())


def atlas_available():
    return ATLAS.exists()


def _search_atlas(name, limit):
    """
    Prefix search in the local atlas. Ranking, bigger places first within each:
      0  the place's own name, typed in full (4+ letters, so "Sa" doesn't
         put a village called Sa above São Paulo)
      1  the place's own name starts with the text, or one of its other
         names matches exactly (Lisboa -> Lisbon)
      2  one of its other names starts with the text
    """
    key = _fold(name)
    if len(key) < 2:
        return []
    connection = sqlite3.connect(f"file:{ATLAS.as_posix()}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            """
            SELECT p.name, p.region, p.country, p.country_code, p.latitude, p.longitude,
                   p.population,
                   MIN(CASE WHEN n.is_primary AND n.key = :key AND length(:key) >= 4 THEN 0
                            WHEN n.is_primary OR n.key = :key THEN 1
                            ELSE 2 END) AS rank
            FROM names n JOIN places p ON p.id = n.place_id
            WHERE n.key >= :key AND n.key < :key || char(1114111)
            GROUP BY p.id
            ORDER BY rank, p.population DESC
            LIMIT :limit
            """,
            {"key": key, "limit": limit},
        ).fetchall()
    finally:
        connection.close()
    return [
        {
            "name": row[0], "region": row[1] or "", "country": row[2] or "",
            "country_code": row[3] or "", "latitude": round(row[4], 4),
            "longitude": round(row[5], 4), "population": row[6] or 0, "source": "atlas",
        }
        for row in rows
    ]


def _same_place(a, b):
    return (_fold(a["name"]) == _fold(b["name"])
            and abs(a["latitude"] - b["latitude"]) < 0.1
            and abs(a["longitude"] - b["longitude"]) < 0.1)


def _matches_qualifier(place, qualifiers):
    """'Paris, Texas' -> the part after the comma must appear in region or country."""
    haystack = _fold(" ".join([place["region"], place["country"], place["country_code"]]))
    return all(_fold(q) in haystack for q in qualifiers)


def search_places(query, limit=8):
    """
    Return up to `limit` places, each with name, region, country, coordinates
    and the IANA time zone. Raises PlaceSearchError only if every provider fails.
    """
    query = " ".join(query.split())
    if len(query) < 2:
        return []

    key = (_fold(query), limit)
    cached = _cache.get(key)
    if cached and time.time() - cached[0] < CACHE_TTL_SECONDS:
        _cache.move_to_end(key)
        return cached[1]

    # Geocoders match place names, not "City, Country", so search on the name
    # and use the rest of the text as a filter.
    name, *qualifiers = [part.strip() for part in query.split(",")]
    qualifiers = [q for q in qualifiers if q]

    results, failures = [], 0
    if atlas_available():
        # Ask for more than we show when filtering by "City, Country".
        for place in _search_atlas(name, 200 if qualifiers else limit):
            if not qualifiers or _matches_qualifier(place, qualifiers):
                results.append(place)
        results = results[:limit]

    online = [] if results else [_search_open_meteo, _search_photon]
    for provider in online:
        if len(results) >= ENOUGH_RESULTS:
            break
        try:
            found = provider(name, max(limit * 2, 10) if qualifiers else limit)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError):
            failures += 1
            continue
        for place in found:
            if qualifiers and not _matches_qualifier(place, qualifiers):
                continue
            if not any(_same_place(place, existing) for existing in results):
                results.append(place)

    if online and failures == len(online) and not atlas_available():
        raise PlaceSearchError("Place search is unavailable right now.")

    results = results[:limit]
    for place in results:
        place["timezone"] = timezone_for(place["latitude"], place["longitude"])
        place["label"] = ", ".join(p for p in (place["name"], place["region"], place["country"]) if p)

    _cache[key] = (time.time(), results)
    if len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return results
