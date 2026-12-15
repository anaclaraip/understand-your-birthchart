"""
The local world atlas (data/places.sqlite, built from GeoNames). These run
offline. Skipped if the atlas hasn't been built yet.
"""

import pytest

import places

pytestmark = pytest.mark.skipif(not places.atlas_available(),
                                reason="run tools/build_places_db.py first")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    places._cache.clear()

    def refuse(name, limit):
        raise AssertionError("the atlas should have answered without going online")
    monkeypatch.setattr(places, "_search_open_meteo", refuse)
    monkeypatch.setattr(places, "_search_photon", refuse)


def first(query):
    return places.search_places(query)[0]


@pytest.mark.parametrize("query,label,zone", [
    ("Recife", "Recife, Pernambuco, Brazil", "America/Recife"),
    ("Heilbronn", "Heilbronn, Baden-Wurttemberg, Germany", "Europe/Berlin"),
    ("Bad Friedrichshall", "Bad Friedrichshall, Baden-Wurttemberg, Germany", "Europe/Berlin"),
    ("Juazeiro do Norte", "Juazeiro do Norte, Ceará, Brazil", "America/Fortaleza"),
    ("Tromsø", "Tromsø, Troms, Norway", "Europe/Oslo"),
    ("Mumbai", "Mumbai, Maharashtra, India", "Asia/Kolkata"),
])
def test_cities_and_small_towns(query, label, zone):
    place = first(query)
    assert place["label"] == label
    assert place["timezone"] == zone


@pytest.mark.parametrize("query,label", [
    ("sao paulo", "São Paulo, São Paulo, Brazil"),     # no accents typed
    ("São Pau", "São Paulo, São Paulo, Brazil"),       # half typed
    ("Lisboa", "Lisbon, Lisbon, Portugal"),            # local-language name
    ("München", "Munich, Bavaria, Germany"),
    ("Muenchen", "Munich, Bavaria, Germany"),
    ("Mailand", "Milan, Lombardy, Italy"),
    ("Nueva York", "New York City, New York, United States"),
    ("Sa", "São Paulo, São Paulo, Brazil"),            # 2 letters: biggest first
])
def test_spellings_and_languages(query, label):
    assert first(query)["label"] == label


def test_same_name_places_are_told_apart_by_region_and_country():
    # Label plus coordinates (both shown in the dropdown) tell every result apart.
    results = places.search_places("Springfield")
    keys = [(p["label"], p["latitude"], p["longitude"]) for p in results]
    assert len(keys) == len(set(keys)) >= 5
    assert len({p["region"] for p in results}) >= 4


def test_city_comma_country_filter():
    results = places.search_places("Paris, Texas")
    assert results and all("Texas" in p["label"] for p in results)
    results = places.search_places("Santiago, Chile")
    assert results[0]["label"].startswith("Santiago, Santiago Metropolitan, Chile")


def test_coordinates_are_accurate():
    place = first("Heilbronn")
    assert abs(place["latitude"] - 49.14) < 0.05 and abs(place["longitude"] - 9.22) < 0.05
