"""
Synastry: two independent charts, inter-chart aspects checked against
directly computed angles, house overlays using the receiver's cusps, and
relationship type changing words only.
"""

import pytest

import app as app_module
from chart import angular_distance, assign_house, calculate_chart, chart_cache_info
from synastry import SYNASTRY_ORBS, compare, synastry_orb

A = {"date": "1995-06-15", "time": "14:30", "latitude": 49.1427, "longitude": 9.2109, "name": "Alex",
     "place": "Heilbronn"}
B = {"date": "1993-11-02", "time": "07:05", "latitude": -23.55, "longitude": -46.63, "name": "Sam",
     "place": "São Paulo"}


@pytest.fixture(scope="module")
def client():
    return app_module.app.test_client()


@pytest.fixture(scope="module")
def result(client):
    response = client.post("/api/synastry", json={"a": A, "b": B, "relationship_type": "romantic"})
    assert response.status_code == 200, response.json
    return response.json


def test_each_chart_is_calculated_independently(result):
    solo_a = app_module.build_natal(A, readings=False)
    solo_b = app_module.build_natal(B, readings=False)
    for solo, combined in ((solo_a, result["a"]), (solo_b, result["b"])):
        assert [b["longitude"] for b in solo["bodies"]] == [b["longitude"] for b in combined["bodies"]]
        assert solo["houses"] == combined["houses"]
    assert result["a"]["input"]["timezone"] == "Europe/Berlin"
    assert result["b"]["input"]["timezone"] == "America/Sao_Paulo"


def test_inter_chart_aspects_match_direct_geometry(result):
    a_points = {p["id"]: p for p in result["a"]["bodies"] + result["a"]["angles"]}
    b_points = {p["id"]: p for p in result["b"]["bodies"] + result["b"]["angles"]}
    assert result["synastry"]["aspects"]
    for aspect in result["synastry"]["aspects"]:
        a, b = a_points[aspect["a_id"]], b_points[aspect["b_id"]]
        separation = angular_distance(a["longitude"], b["longitude"])
        assert aspect["orb_exact"] == pytest.approx(abs(separation - aspect["exact_angle"]), abs=1e-9)
        assert aspect["orb_exact"] <= synastry_orb(aspect["aspect"], None, a, b)
        assert aspect["a_position"] == a["formatted"] and aspect["b_position"] == b["formatted"]


def test_no_aspect_is_missed(result):
    """Every major-aspect pair within orb appears (except the documented mirror-point rule)."""
    found = {(a["a_id"], a["b_id"]) for a in result["synastry"]["aspects"]}
    mirrors = {"descendant", "imum_coeli", "south_node"}
    partners = {"ascendant", "midheaven", "north_node"}
    for a in result["a"]["bodies"] + result["a"]["angles"]:
        for b in result["b"]["bodies"] + result["b"]["angles"]:
            separation = angular_distance(a["longitude"], b["longitude"])
            for name, angle in (("Conjunction", 0), ("Opposition", 180), ("Trine", 120), ("Square", 90), ("Sextile", 60)):
                if abs(separation - angle) <= synastry_orb(name, None, a, b):
                    if (a["id"] in mirrors or b["id"] in mirrors) and name != "Conjunction":
                        continue
                    if (a["id"] in partners or b["id"] in partners) and name == "Opposition":
                        continue
                    assert (a["id"], b["id"]) in found, (a["id"], b["id"], name)


def test_house_overlays_use_the_receivers_houses(result):
    overlays = result["synastry"]["overlays"]
    for item in overlays["a_in_b"]["items"]:
        point = next(p for p in result["a"]["bodies"] + result["a"]["angles"] if p["id"] == item["point_id"])
        assert item["house"] == assign_house(point["longitude"], result["b"]["houses"])
    for item in overlays["b_in_a"]["items"]:
        point = next(p for p in result["b"]["bodies"] + result["b"]["angles"] if p["id"] == item["point_id"])
        assert item["house"] == assign_house(point["longitude"], result["a"]["houses"])
    # The two directions differ in general: they are not the same table twice.
    assert [i["house"] for i in overlays["a_in_b"]["items"]] != [i["house"] for i in overlays["b_in_a"]["items"]]


def test_overlay_reading_names_the_right_people(result):
    items = result["readings"]["items"]
    first = result["synastry"]["overlays"]["a_in_b"]["items"][0]
    assert items[first["id"]]["title"].startswith("Alex's") and "Sam's" in items[first["id"]]["title"]


def test_unknown_birth_time_removes_overlays_instead_of_guessing(client):
    b_unknown = dict(B, time=None, time_known=False)
    data = client.post("/api/synastry", json={"a": A, "b": b_unknown}).json
    assert data["synastry"]["overlays"]["a_in_b"] == {"available": False, "giver": "a", "receiver": "b", "items": []}
    assert data["synastry"]["overlays"]["b_in_a"]["available"] is True
    assert "a_in_b" in data["readings"]["overlays_unavailable"]
    assert not any(a["b_id"] in ("ascendant", "midheaven") for a in data["synastry"]["aspects"])
    assert data["readings"]["overview"]["limitations"]


def test_relationship_type_changes_words_not_numbers(client, result):
    before = chart_cache_info().hits
    other = client.post("/api/synastry", json={"a": A, "b": B, "relationship_type": "professional"}).json
    assert other["synastry"] == result["synastry"]
    assert other["a"]["bodies"] == result["a"]["bodies"]
    aspect_id = result["synastry"]["aspects"][0]["id"]
    romantic = result["readings"]["items"][aspect_id]
    professional = other["readings"]["items"][aspect_id]
    assert romantic["title"] == professional["title"]
    assert romantic["sections"] != professional["sections"]
    assert [c["key"] for c in result["readings"]["overview"]["categories"]] != \
           [c["key"] for c in other["readings"]["overview"]["categories"]]
    assert "attraction" not in [c["key"] for c in other["readings"]["overview"]["categories"]]
    # Both charts came from the cache: switching type recalculated nothing.
    assert chart_cache_info().hits >= before + 2


def test_readings_only_returns_just_the_words(client):
    response = client.post("/api/synastry", json={"a": A, "b": B, "relationship_type": "family", "readings_only": True})
    assert set(response.json) == {"readings"}
    assert response.json["readings"]["relationship_type"] == "family"


def test_aspect_reading_has_the_ten_required_parts(result):
    aspect = result["synastry"]["aspects"][0]
    reading = result["readings"]["items"][aspect["id"]]
    text = " ".join(p for s in reading["sections"] for p in s["paragraphs"])
    keys = [s["key"] for s in reading["sections"]]
    assert {"contact", "sides", "how", "context", "constructive", "challenges"} <= set(keys)
    assert aspect["a_position_precise"] in text and aspect["b_position_precise"] in text
    assert aspect["orb_formatted"] in text and aspect["aspect"].lower() in text
    assert "Alex's" in text and "Sam's" in text
    assert "romantic" in " ".join(s["label"] for s in reading["sections"]).lower()


def test_shared_degree_without_angle_is_not_called_an_aspect(result):
    for item in result["readings"]["degrees"]["shared_degree"]:
        if not item["is_aspect"]:
            assert "don't form an aspect" in item["text"]
            assert "coincidence" in item["text"]


def test_no_compatibility_score_anywhere(result):
    import json
    text = json.dumps(result["readings"]).lower()
    assert "%" not in text
    for word in ("destined", "soulmate", "will fail", "meant to be together"):
        assert word not in text


def test_bad_input_and_unknown_type(client):
    assert client.post("/api/synastry", json={"a": A}).status_code == 400
    response = client.post("/api/synastry", json={"a": A, "b": B, "relationship_type": "enemies"})
    assert response.status_code == 400
    response = client.post("/api/synastry", json={"a": A, "b": dict(B, date="1993-02-30")})
    assert response.status_code == 400 and "Sam" in response.json["error"]
