"""
Interpretation tests: the content is complete, every template fills, and
every reading is grounded in the chart it was built from.
"""

import random
import re

import pytest

import chart
from interpretations import build_readings, glossary
from interpretations.engine import SIGN_ORDER, content, point_reading, ChartIndex

GLOSSARY_MARK = re.compile(r"\[\[([^\]]+)\]\]")
POINT_IDS = list(content()["points"])
SPECIFIC_PLACEMENTS = ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn",
                       "uranus", "neptune", "pluto", "chiron", "north_node", "ascendant", "midheaven"]


def all_text(reading):
    parts = [reading.get("title", ""), reading.get("subtitle", ""), reading.get("summary", "")]
    for s in reading.get("sections", []):
        parts.append(s["label"])
        parts.extend(s["paragraphs"])
    return "\n".join(parts)


def assert_clean(text):
    assert "{" not in text and "}" not in text, text
    for term in GLOSSARY_MARK.findall(text):
        assert term in glossary(), f"[[{term}]] has no glossary entry"


# --------------------------------------------------------------------------
# Content completeness
# --------------------------------------------------------------------------

@pytest.mark.parametrize("point_id", SPECIFIC_PLACEMENTS)
def test_every_point_has_a_written_paragraph_for_every_sign(point_id):
    placements = content()["placements"][point_id]
    assert set(placements) == set(SIGN_ORDER)
    for sign, entry in placements.items():
        assert len(entry["text"]) > 60 and len(entry["everyday"]) > 30, (point_id, sign)


def test_outer_planet_texts_contain_no_hand_written_dates():
    # Dates come from the engine; a year in the text would be wrong for some births.
    for planet in ("uranus", "neptune", "pluto"):
        for entry in content()["placements"][planet].values():
            assert not re.search(r"\b1[89]\d\d|20\d\d\b", entry["text"])


def test_all_content_glossary_terms_exist():
    for name in ("points", "signs", "houses", "aspects", "pairs", "placements"):
        assert_clean_terms(content()[name])


def assert_clean_terms(node):
    if isinstance(node, dict):
        for value in node.values():
            assert_clean_terms(value)
    elif isinstance(node, list):
        for value in node:
            assert_clean_terms(value)
    elif isinstance(node, str):
        for term in GLOSSARY_MARK.findall(node):
            assert term in glossary(), term


# --------------------------------------------------------------------------
# Every point in every sign in every house
# --------------------------------------------------------------------------

def synthetic_index(point_id, sign, house):
    """A minimal chart with one point placed where we want it."""
    sign_index = SIGN_ORDER.index(sign)
    point = {
        "id": point_id, "name": content()["points"][point_id]["name"],
        "kind": "angle" if content()["points"][point_id].get("natural_house") else "planet",
        "sign": sign, "sign_index": sign_index, "formatted": f"15° {sign[:3]} 00'",
        "longitude": sign_index * 30 + 15, "house": house, "dignities": [], "retrograde": False,
    }
    fake = {"bodies": [point], "angles": [], "houses": [], "aspects": [], "separations": {},
            "input": {"time_known": house is not None, "house_system": "Placidus"}}
    return ChartIndex(fake), point


@pytest.mark.parametrize("point_id", POINT_IDS)
def test_point_reading_for_every_sign_and_house(point_id):
    for sign in SIGN_ORDER:
        for house in list(range(1, 13)) + [None]:
            index, point = synthetic_index(point_id, sign, house)
            reading = point_reading(index, point)
            keys = [s["key"] for s in reading["sections"]]
            assert keys == ["represents", "sign", "house", "combined", "everyday"]
            assert all(s["paragraphs"] for s in reading["sections"]), (point_id, sign, house)
            assert reading["title"] == f"{point['name']} in {sign}"
            assert_clean(all_text(reading))


# --------------------------------------------------------------------------
# Grounding: readings match the chart they were built from
# --------------------------------------------------------------------------

def random_charts(count, seed=7):
    rng = random.Random(seed)
    zones = [("Europe/Berlin", 52.5, 13.4), ("America/Sao_Paulo", -23.55, -46.63),
             ("Asia/Tokyo", 35.68, 139.65), ("Australia/Sydney", -33.87, 151.21),
             ("America/New_York", 40.71, -74.0), ("Atlantic/Reykjavik", 64.15, -21.94)]
    for _ in range(count):
        zone, lat, lon = rng.choice(zones)
        date = f"{rng.randint(1900, 2030)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
        time = f"{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}"
        known = rng.random() > 0.15
        system = rng.choice(["placidus", "whole_sign", "koch", "equal"])
        yield chart.calculate_chart(date, time if known else None, zone, lat, lon,
                                    house_system=system, time_known=known)


@pytest.mark.parametrize("result", list(random_charts(60)), ids=lambda r: r["computation"]["local"])
def test_readings_are_grounded_in_the_chart(result):
    readings = build_readings(result)
    items, pairs = readings["items"], readings["pairs"]
    points = {p["id"]: p for p in result["bodies"] + result["angles"]}

    for point_id, point in points.items():
        reading = items[point_id]
        # Title states the calculated sign; subtitle the calculated position.
        assert reading["title"] == f"{point['name']} in {point['sign']}"
        assert point["formatted"] in reading["subtitle"]
        if point.get("house") and point.get("kind") != "angle":
            assert f"sits in your {point['house']}" in all_text(reading).replace("st house", "").replace(
                "nd house", "").replace("rd house", "").replace("th house", "")
        # Every aspect it links to really exists and involves it.
        for link in reading["links"]:
            if "__" in link:
                aspect = next(a for a in result["aspects"] if a["id"] == link)
                assert point_id in (aspect["from_id"], aspect["to_id"])
        assert_clean(all_text(reading))

    for aspect in result["aspects"]:
        reading = items[aspect["id"]]
        assert f"{aspect['orb']}°" in all_text(reading)
        assert reading["links"] == [aspect["from_id"], aspect["to_id"]]
        assert_clean(all_text(reading))

    for key, pair in pairs.items():
        a, b = key.split("__")
        aspect = next((x for x in result["aspects"] if {x["from_id"], x["to_id"]} == {a, b}), None)
        if aspect:
            assert pair["aspect_id"] == aspect["id"]
        else:
            assert pair["aspect_id"] is None
            assert_clean(all_text(pair))

    for house in result["houses"]:
        text = all_text(items[house["id"]])
        assert house["formatted"] in text
        for b in result["bodies"]:
            if b["house"] == house["number"]:
                assert b["name"] in text

    if not result["input"]["time_known"]:
        assert not any(k.startswith("house_") for k in items)


def test_mars_example_from_the_brief_reads_as_one_interpretation():
    result = chart.calculate_chart("1995-06-15", "14:30", "Europe/Berlin", 49.1427, 9.2109)
    mars = build_readings(result)["items"]["mars"]
    combined = next(s for s in mars["sections"] if s["key"] == "combined")["paragraphs"][0]
    # The combined sentence uses Mars's drive, Virgo's style and the 11th house's area together.
    assert "go after what you want" in combined
    assert "carefully and practically" in combined
    assert "friendships" in combined
