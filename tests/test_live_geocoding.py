"""
Live checks against the real geocoding services. Skipped automatically when
there is no internet connection, so the rest of the suite still runs offline.
Run only these with:  pytest -m live
"""

import pytest

import places

pytestmark = pytest.mark.live


@pytest.fixture(autouse=True)
def online_only(monkeypatch):
    """Test the online fallback itself, not the local atlas."""
    monkeypatch.setattr(places, "ATLAS", places.ATLAS.with_name("missing.sqlite"))


def search_or_skip(query):
    places._cache.clear()
    try:
        return places.search_places(query)
    except places.PlaceSearchError:
        pytest.skip("geocoding services unreachable")


@pytest.mark.parametrize("query,expected_label,expected_zone", [
    ("Recife", "Recife, Pernambuco, Brazil", "America/Recife"),
    ("sao paulo", "São Paulo, São Paulo, Brazil", "America/Sao_Paulo"),
    ("Paris, Texas", "Paris, Texas, United States", "America/Chicago"),
    ("Tromsø", "Tromsø, Troms, Norway", "Europe/Oslo"),
    ("Mumbai", "Mumbai, Maharashtra, India", "Asia/Kolkata"),
    ("Nairobi", "Nairobi, Nairobi County, Kenya", "Africa/Nairobi"),
])
def test_real_cities_resolve(query, expected_label, expected_zone):
    results = search_or_skip(query)
    match = next((r for r in results if r["label"] == expected_label), None)
    assert match, [r["label"] for r in results]
    assert match["timezone"] == expected_zone


def test_same_name_in_different_countries_is_distinguished():
    results = search_or_skip("Springfield")
    keys = [(r["label"], r["latitude"], r["longitude"]) for r in results]
    assert len(set(keys)) == len(keys) >= 3
