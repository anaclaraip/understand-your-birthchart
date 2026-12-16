"""
Web layer and place search. The geocoders are replaced by fakes here so the
tests are repeatable offline; tests/test_live_geocoding.py hits the real ones.
"""

import urllib.error

import pytest

import app as app_module
import places


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


BERLIN = {"date": "1995-06-15", "time": "14:30", "latitude": 49.1427, "longitude": 9.2109}


# --------------------------------------------------------------------------
# /api/chart
# --------------------------------------------------------------------------

def test_chart_finds_time_zone_from_coordinates(client):
    response = client.post("/api/chart", json=BERLIN)
    data = response.get_json()
    assert response.status_code == 200
    assert data["input"]["timezone"] == "Europe/Berlin"
    assert data["computation"]["utc"] == "1995-06-15 12:30 UTC"
    assert "mars" in data["readings"]["items"]
    assert "orb" in data["glossary"]


def test_latitude_zero_is_not_missing(client):
    response = client.post("/api/chart", json={**BERLIN, "latitude": 0, "longitude": 0})
    assert response.status_code == 200


@pytest.mark.parametrize("change,message", [
    ({"date": "2023-02-30"}, "not a real calendar date"),
    ({"date": "15/06/1995"}, "YYYY-MM-DD"),
    ({"date": "1700-01-01"}, "between 1800 and 2100"),
    ({"time": "25"}, "HH:MM"),
    ({"latitude": 95}, "Latitude"),
    ({"longitude": "east"}, "numbers"),
    ({"timezone": "Mars/Olympus"}, "Unknown time zone"),
    ({"house_system": "made_up"}, "Unknown house system"),
])
def test_bad_input_returns_readable_errors(client, change, message):
    response = client.post("/api/chart", json={**BERLIN, **change})
    assert response.status_code == 400
    assert message in response.get_json()["error"]


def test_missing_time_is_an_error_unless_declared_unknown(client):
    without_time = {k: v for k, v in BERLIN.items() if k != "time"}
    assert client.post("/api/chart", json=without_time).status_code == 400
    response = client.post("/api/chart", json={**without_time, "time_known": False})
    data = response.get_json()
    assert response.status_code == 200
    assert data["houses"] == []
    assert not any(k.startswith("house_") for k in data["readings"]["items"])


def test_non_json_body_is_rejected(client):
    response = client.post("/api/chart", data="hello", content_type="text/plain")
    assert response.status_code == 400


def test_ambiguous_time_fold_switches_the_moment(client):
    base = {"date": "2023-10-29", "time": "02:30", "latitude": 52.5, "longitude": 13.4}
    first = client.post("/api/chart", json=base).get_json()
    second = client.post("/api/chart", json={**base, "fold": 1}).get_json()
    assert first["computation"]["utc"] != second["computation"]["utc"]


# --------------------------------------------------------------------------
# /api/timezone
# --------------------------------------------------------------------------

def test_timezone_endpoint_reports_historical_offset_and_gaps(client):
    data = client.get("/api/timezone?latitude=-23.55&longitude=-46.63&date=1995-12-01&time=12:00").get_json()
    assert data["timezone"] == "America/Sao_Paulo"
    assert data["utc_offset"] == "UTC−2" and data["daylight_saving"] is True

    gap = client.get("/api/timezone?latitude=52.5&longitude=13.4&date=2023-03-26&time=02:30").get_json()
    assert gap["time_status"] == "nonexistent"


def test_timezone_endpoint_accepts_birth_data_in_a_post_body(client):
    # The page uses POST so birth dates and times stay out of URLs and logs.
    data = client.post("/api/timezone", json={"latitude": -23.55, "longitude": -46.63,
                                              "date": "1995-12-01", "time": "12:00", "fold": "0"}).get_json()
    assert data["timezone"] == "America/Sao_Paulo" and data["utc_offset"] == "UTC−2"
    assert client.post("/api/timezone", json={"latitude": 1, "longitude": 1, "date": "2000-01-01",
                                              "time": 1200}).status_code == 400
    assert client.post("/api/timezone", data="nope").status_code == 400


# --------------------------------------------------------------------------
# /api/places and places.py
# --------------------------------------------------------------------------

def fake_open_meteo(results):
    return lambda name, limit: [dict(r) for r in results]


def place(name, region, country, lat, lon, source="open-meteo"):
    return {"name": name, "region": region, "country": country, "country_code": "",
            "latitude": lat, "longitude": lon, "population": 0, "source": source}


@pytest.fixture(autouse=True)
def online_only(monkeypatch):
    """These tests cover the online fallback path, so hide the local atlas."""
    places._cache.clear()
    monkeypatch.setattr(places, "ATLAS", places.ATLAS.with_name("missing.sqlite"))


def test_search_adds_time_zone_and_label(monkeypatch):
    monkeypatch.setattr(places, "_search_open_meteo", fake_open_meteo([
        place("Recife", "Pernambuco", "Brazil", -8.05, -34.88),
        place("Recife", "Cova Lima", "Timor-Leste", -9.3, 125.2),
        place("Recife", "", "Portugal", 41.2, -8.4)]))
    results = places.search_places("Recife")
    assert results[0]["label"] == "Recife, Pernambuco, Brazil"
    assert results[0]["timezone"] == "America/Recife"
    assert results[1]["timezone"] == "Asia/Dili"


def test_search_uses_photon_when_open_meteo_fails(monkeypatch):
    def broken(name, limit):
        raise urllib.error.URLError("down")
    monkeypatch.setattr(places, "_search_open_meteo", broken)
    monkeypatch.setattr(places, "_search_photon", fake_open_meteo([
        place("Lisbon", "Lisbon", "Portugal", 38.72, -9.14, "photon")]))
    assert places.search_places("Lisbon")[0]["source"] == "photon"


def test_search_raises_when_every_provider_fails(monkeypatch, client):
    def broken(name, limit):
        raise TimeoutError()
    monkeypatch.setattr(places, "_search_open_meteo", broken)
    monkeypatch.setattr(places, "_search_photon", broken)
    with pytest.raises(places.PlaceSearchError):
        places.search_places("Anywhere")
    response = client.get("/api/places?q=Anywhere")
    assert response.status_code == 503
    assert response.get_json()["fallback"] == "manual"


def test_comma_qualifier_filters_by_region_or_country(monkeypatch):
    monkeypatch.setattr(places, "_search_open_meteo", fake_open_meteo([
        place("Paris", "Île-de-France", "France", 48.85, 2.35),
        place("Paris", "Texas", "United States", 33.66, -95.55)]))
    results = places.search_places("Paris, Texas")
    assert [r["country"] for r in results] == ["United States"]


def test_duplicates_from_two_providers_are_merged(monkeypatch):
    monkeypatch.setattr(places, "_search_open_meteo", fake_open_meteo([
        place("São Paulo", "São Paulo", "Brazil", -23.55, -46.63)]))
    monkeypatch.setattr(places, "_search_photon", fake_open_meteo([
        place("Sao Paulo", "São Paulo", "Brazil", -23.56, -46.64, "photon")]))
    assert len(places.search_places("sao paulo")) == 1


def test_short_queries_are_not_sent(client, monkeypatch):
    called = []
    monkeypatch.setattr(places, "_search_open_meteo", lambda n, l: called.append(n) or [])
    assert client.get("/api/places?q=a").get_json() == {"results": []}
    assert called == []


def test_timezone_for_open_ocean_and_poles():
    assert places.timezone_for(0, -30).startswith("Etc/")
    assert places.timezone_for(-89.9, 0)
