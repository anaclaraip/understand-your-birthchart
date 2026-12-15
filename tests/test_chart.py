"""
Calculation tests, checked against independently published astronomical
events rather than against the engine's own earlier output.
"""

import math

import pytest
import swisseph as swe

import chart


def body(result, body_id):
    return next(b for b in result["bodies"] if b["id"] == body_id)


def angle(result, angle_id):
    return next(a for a in result["angles"] if a["id"] == angle_id)


# --------------------------------------------------------------------------
# Positions against known events
# --------------------------------------------------------------------------

def test_total_solar_eclipse_1999_sun_and_moon_together_in_leo():
    # Total solar eclipse of 11 August 1999, greatest eclipse 11:03 UT,
    # widely published at 18°21' Leo.
    result = chart.calculate_chart("1999-08-11", "11:03", "UTC", 48.0, 2.0)
    sun, moon = body(result, "sun"), body(result, "moon")
    assert sun["sign"] == "Leo" and moon["sign"] == "Leo"
    assert sun["degree"] == 18
    assert chart.angular_distance(sun["longitude"], moon["longitude"]) < 0.5
    assert any(a["from_id"] == "sun" and a["to_id"] == "moon" and a["aspect"] == "Conjunction"
               for a in result["aspects"])


@pytest.mark.parametrize("date,time,expected", [
    ("2000-03-20", "07:35", 0.0),     # March equinox 2000, 07:35 UT
    ("2021-06-21", "03:32", 90.0),    # June solstice 2021, 03:32 UT
    ("2022-12-21", "21:48", 270.0),   # December solstice 2022, 21:48 UT
])
def test_sun_is_on_the_cardinal_point_at_equinoxes_and_solstices(date, time, expected):
    result = chart.calculate_chart(date, time, "UTC", 0, 0)
    assert chart.angular_distance(body(result, "sun")["longitude"], expected) < 0.02


def test_mercury_retrograde_april_2023():
    # Mercury stationed retrograde on 21 April 2023 and direct on 14 May 2023.
    before = chart.calculate_chart("2023-04-10", "12:00", "UTC", 0, 0)
    during = chart.calculate_chart("2023-05-01", "12:00", "UTC", 0, 0)
    after = chart.calculate_chart("2023-05-25", "12:00", "UTC", 0, 0)
    assert body(before, "mercury")["retrograde"] is False
    assert body(during, "mercury")["retrograde"] is True
    assert body(after, "mercury")["retrograde"] is False


def test_chiron_is_calculated():
    # Chiron was in Virgo through 1995 (entered Sept 1993... left Sept 1996 approx).
    result = chart.calculate_chart("1995-06-15", "14:30", "Europe/Berlin", 49.14, 9.21)
    assert body(result, "chiron")["sign"] == "Virgo"


def test_chiron_is_calculated_on_other_threads_too():
    # The web server calculates on worker threads; the ephemeris path is per-thread.
    import threading
    results = {}
    worker = threading.Thread(target=lambda: results.update(
        chart=chart.calculate_chart("1987-03-03", "08:15", "America/Recife", -8.05, -34.88)))
    worker.start()
    worker.join()
    assert body(results["chart"], "chiron")["sign"] == "Gemini"
    assert not results["chart"]["notes"]


def test_pluto_scorpio_period_matches_published_ingresses():
    # Pluto entered Scorpio in November 1983 and left for good in November 1995.
    result = chart.calculate_chart("1990-01-01", "12:00", "UTC", 0, 0)
    assert body(result, "pluto")["sign_period"] == {"start": "1983-11", "end": "1995-11"}


def test_south_node_is_exactly_opposite_north_node():
    result = chart.calculate_chart("1987-03-03", "08:15", "America/Recife", -8.05, -34.88)
    north, south = body(result, "north_node"), body(result, "south_node")
    assert chart.angular_distance(north["longitude"], south["longitude"]) == pytest.approx(180, abs=1e-3)


# --------------------------------------------------------------------------
# Houses and angles
# --------------------------------------------------------------------------

def test_ascendant_matches_textbook_formula():
    """
    Independent check that latitude and longitude reach the ephemeris in the
    right order (swapping them is a classic bug):
        Asc = atan2(cos RAMC, -(sin ε tan φ + cos ε sin RAMC))
    """
    latitude, longitude = 51.5, -0.13
    result = chart.calculate_chart("2010-10-10", "10:10", "Europe/London", latitude, longitude)
    jd = result["computation"]["julian_day"]
    ramc = math.radians((swe.sidtime(jd) * 15 + longitude) % 360)
    eps = math.radians(swe.calc_ut(jd, swe.ECL_NUT)[0][0])
    phi = math.radians(latitude)
    asc = math.degrees(math.atan2(math.cos(ramc),
                                  -(math.sin(eps) * math.tan(phi) + math.cos(eps) * math.sin(ramc)))) % 360
    assert chart.angular_distance(angle(result, "ascendant")["longitude"], asc) < 0.05


def test_descendant_and_ic_are_opposite_their_angles():
    result = chart.calculate_chart("2001-05-05", "05:05", "Asia/Tokyo", 35.68, 139.65)
    assert chart.angular_distance(angle(result, "ascendant")["longitude"],
                                  angle(result, "descendant")["longitude"]) == pytest.approx(180, abs=1e-3)
    assert chart.angular_distance(angle(result, "midheaven")["longitude"],
                                  angle(result, "imum_coeli")["longitude"]) == pytest.approx(180, abs=1e-3)


def test_every_body_is_in_exactly_the_house_its_cusps_say():
    result = chart.calculate_chart("1995-06-15", "14:30", "Europe/Berlin", 49.14, 9.21)
    cusps = [h["longitude"] for h in result["houses"]]
    for b in result["bodies"]:
        start, end = cusps[b["house"] - 1], cusps[b["house"] % 12]
        assert (b["longitude"] - start) % 360 < (end - start) % 360


def test_whole_sign_houses_start_at_zero_degrees():
    result = chart.calculate_chart("1995-06-15", "14:30", "Europe/Berlin", 49.14, 9.21,
                                   house_system="whole_sign")
    assert all(h["longitude"] % 30 == pytest.approx(0, abs=1e-6) for h in result["houses"])


def test_polar_birth_falls_back_instead_of_crashing():
    # Tromsø, 69.65° N: Placidus cannot be constructed there.
    result = chart.calculate_chart("1990-06-01", "12:00", "Europe/Oslo", 69.65, 18.96)
    assert result["input"]["house_system_key"] == "porphyry"
    assert any(n["code"] == "house_system_fallback" for n in result["notes"])
    assert len(result["houses"]) == 12


def test_equator_and_greenwich_are_valid():
    result = chart.calculate_chart("2000-01-01", "00:00", "UTC", 0, 0)
    assert len(result["houses"]) == 12


# --------------------------------------------------------------------------
# Time zones and daylight saving
# --------------------------------------------------------------------------

@pytest.mark.parametrize("date,time,zone,offset,dst", [
    ("1995-06-15", "14:30", "Europe/Berlin", "UTC+2", True),
    ("1995-12-15", "14:30", "Europe/Berlin", "UTC+1", False),
    ("1995-12-01", "12:00", "America/Sao_Paulo", "UTC−2", True),     # Brazil had DST then
    ("2023-12-01", "12:00", "America/Sao_Paulo", "UTC−3", False),    # abolished in 2019
    ("1990-07-01", "12:00", "Asia/Kolkata", "UTC+5:30", False),
    ("1945-07-01", "12:00", "Europe/London", "UTC+2", True),         # British Double Summer Time
])
def test_historical_utc_offsets(date, time, zone, offset, dst):
    result = chart.calculate_chart(date, time, zone, 0, 0)
    assert result["computation"]["utc_offset"] == offset
    assert result["computation"]["daylight_saving"] is dst


def test_nonexistent_clock_time_is_flagged():
    result = chart.calculate_chart("2023-03-26", "02:30", "Europe/Berlin", 52.5, 13.4)
    assert result["computation"]["time_status"] == "nonexistent"
    assert any(n["code"] == "nonexistent_time" for n in result["notes"])


def test_ambiguous_clock_time_is_flagged_and_fold_chooses():
    first = chart.calculate_chart("2023-10-29", "02:30", "Europe/Berlin", 52.5, 13.4, fold=0)
    second = chart.calculate_chart("2023-10-29", "02:30", "Europe/Berlin", 52.5, 13.4, fold=1)
    assert first["computation"]["time_status"] == "ambiguous"
    assert first["computation"]["utc"] == "2023-10-29 00:30 UTC"
    assert second["computation"]["utc"] == "2023-10-29 01:30 UTC"


def test_unknown_time_zone_is_a_user_error():
    with pytest.raises(chart.ChartInputError):
        chart.calculate_chart("2000-01-01", "12:00", "Mars/Olympus", 0, 0)


# --------------------------------------------------------------------------
# Unknown birth time
# --------------------------------------------------------------------------

def test_unknown_time_has_no_houses_or_angles():
    result = chart.calculate_chart("1995-06-15", None, "Europe/Berlin", 49.14, 9.21, time_known=False)
    assert result["houses"] == [] and result["angles"] == []
    assert all(b["house"] is None for b in result["bodies"])
    assert result["computation"]["local"].endswith("12:00")
    assert any(n["code"] == "time_unknown" for n in result["notes"])


def test_unknown_time_flags_moon_sign_change():
    # Find a day in January 2000 when the Moon changes sign (it does every
    # ~2.5 days), using the engine itself only to locate the day.
    for day in range(1, 29):
        date = f"2000-01-{day:02d}"
        start = body(chart.calculate_chart(date, "00:00", "UTC", 0, 0), "moon")["sign"]
        end = body(chart.calculate_chart(date, "23:59", "UTC", 0, 0), "moon")["sign"]
        if start != end:
            break
    result = chart.calculate_chart(date, None, "UTC", 0, 0, time_known=False)
    moon = body(result, "moon")
    assert moon["sign_uncertain"] is True
    assert moon["possible_signs"] == [start, end]


def test_unknown_time_marks_aspects_that_do_not_hold_all_day():
    result = chart.calculate_chart("2000-01-15", None, "UTC", 0, 0, time_known=False)
    assert all(a["certainty"] in ("certain", "uncertain") for a in result["aspects"])
    # Slow pairs cannot change within a day.
    for a in result["aspects"]:
        if {a["from_id"], a["to_id"]} <= {"jupiter", "saturn", "uranus", "neptune", "pluto"}:
            assert a["certainty"] == "certain"


# --------------------------------------------------------------------------
# Aspects
# --------------------------------------------------------------------------

def test_aspects_are_within_their_orbs_and_not_duplicated():
    result = chart.calculate_chart("1995-06-15", "14:30", "Europe/Berlin", 49.14, 9.21)
    seen = set()
    for a in result["aspects"]:
        pair = frozenset((a["from_id"], a["to_id"]))
        assert pair not in seen
        seen.add(pair)
        assert a["orb"] <= a["allowed_orb"]
        assert pair != frozenset(("north_node", "south_node"))
        assert pair != frozenset(("ascendant", "midheaven"))


def test_major_only_by_default():
    result = chart.calculate_chart("1995-06-15", "14:30", "Europe/Berlin", 49.14, 9.21)
    assert {a["weight"] for a in result["aspects"]} == {"major"}


def test_separations_cover_every_pair():
    result = chart.calculate_chart("1995-06-15", "14:30", "Europe/Berlin", 49.14, 9.21)
    points = result["bodies"] + result["angles"]
    assert len(result["separations"]) == len(points) * (len(points) - 1) // 2
