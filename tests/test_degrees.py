"""
Degree-level techniques: exact positions, degree theory, critical degrees,
anaretic/initial degrees, decans and the Sabian numbering convention.
Expected values are worked out by hand from the documented conventions.
"""

import pytest

import app as app_module
from chart import SIGNS, dms, format_dms, split_position
from degrees import (CONVENTIONS, critical_degree, decan, degree_profile, degree_theory_sign, degrees_for_sign,
                     sabian_degree, sign_phase, whole_degree)


def lon(sign, degree, minute=0, second=0):
    return SIGNS.index(sign) * 30 + degree + minute / 60 + second / 3600


# --- exact positions --------------------------------------------------------

def test_split_position_keeps_arcseconds_and_truncates():
    p = split_position(lon("Leo", 17, 32, 8.9))
    assert (p["sign"], p["degree"], p["minute"], p["second"]) == ("Leo", 17, 32, 8)
    assert p["formatted"] == "17°32' Leo"
    assert p["formatted_precise"] == "17°32'08\" Leo"
    assert p["degree_in_sign"] == pytest.approx(17 + 32 / 60 + 8.9 / 3600)


def test_end_of_sign_never_rounds_into_the_next_sign():
    # 29°59'59.8" Leo: rounding would print 30° or Virgo. Truncation keeps it in Leo.
    p = split_position(lon("Leo", 29, 59, 59.8))
    assert (p["sign"], p["degree"], p["minute"], p["second"]) == ("Leo", 29, 59, 59)


def test_dms_handles_float_noise_on_whole_degrees():
    assert dms(17.0) == (17, 0, 0)
    assert dms(16.999999999999996) == (17, 0, 0)
    assert format_dms(0.5513) == "0°33'"


def test_chart_longitudes_are_not_rounded():
    chart = app_module.build_natal({"date": "1995-06-15", "time": "14:30", "latitude": 49.14, "longitude": 9.21},
                                   readings=False)
    # More than four decimal places survive: the engine no longer rounds.
    assert any(len(repr(b["longitude"]).split(".")[1]) > 4 for b in chart["bodies"])
    for body in chart["bodies"]:
        p = split_position(body["longitude"])
        assert body["formatted"] == p["formatted"]


# --- degree theory ------------------------------------------------------------

def test_degree_theory_matches_the_brief_example():
    assert degrees_for_sign("Leo") == [5, 17, 29]


@pytest.mark.parametrize("degree,sign", [
    (1, "Aries"), (13, "Aries"), (25, "Aries"), (2, "Taurus"), (14, "Taurus"), (26, "Taurus"),
    (4, "Cancer"), (6, "Virgo"), (18, "Virgo"), (11, "Aquarius"), (23, "Aquarius"),
    (0, "Pisces"), (12, "Pisces"), (24, "Pisces"),
])
def test_degree_theory_table(degree, sign):
    assert degree_theory_sign(degree) == sign


def test_degree_theory_covers_every_degree_once():
    covered = sorted(d for sign in SIGNS for d in degrees_for_sign(sign))
    assert covered == list(range(30))


def test_degree_theory_uses_the_whole_degree_shown():
    # 17°59' is still the 17° whole degree (Leo), not 18° (Virgo).
    assert degree_profile(lon("Aries", 17, 59))["degree_theory"]["sign"] == "Leo"
    # 17° Leo and 12° Leo give different degree-theory signs.
    assert degree_profile(lon("Leo", 17, 32))["degree_theory"]["sign"] == "Leo"
    assert degree_profile(lon("Leo", 12, 10))["degree_theory"]["sign"] == "Pisces"
    assert degree_profile(lon("Leo", 17, 32))["degree_theory"]["same_as_placement"] is True


# --- critical, anaretic, initial, phase, decans --------------------------------

@pytest.mark.parametrize("sign,degree,expected", [
    ("Aries", 0, True), ("Cancer", 13, True), ("Capricorn", 26, True), ("Libra", 14, False),
    ("Taurus", 8, True), ("Leo", 9, True), ("Scorpio", 21, True), ("Aquarius", 22, True), ("Leo", 17, False),
    ("Gemini", 4, True), ("Virgo", 17, True), ("Pisces", 13, False), ("Sagittarius", 26, False),
])
def test_critical_degrees_by_modality(sign, degree, expected):
    assert critical_degree(lon(sign, degree, 30))["is_critical"] is expected


def test_anaretic_and_initial():
    assert degree_profile(lon("Scorpio", 29, 5))["anaretic"] is True
    assert degree_profile(lon("Scorpio", 28, 59, 59))["anaretic"] is False
    assert degree_profile(lon("Aries", 0, 40))["initial"] is True
    assert degree_profile(lon("Aries", 1, 0))["initial"] is False


def test_phase_boundaries():
    assert sign_phase(lon("Leo", 9, 59)) == "early"
    assert sign_phase(lon("Leo", 10, 0)) == "middle"
    assert sign_phase(lon("Leo", 20, 0)) == "late"


@pytest.mark.parametrize("sign,degree,triplicity,face", [
    ("Aries", 5, "Aries", "Mars"), ("Aries", 15, "Leo", "Sun"), ("Aries", 25, "Sagittarius", "Venus"),
    ("Taurus", 5, "Taurus", "Mercury"), ("Leo", 15, "Sagittarius", "Jupiter"), ("Leo", 25, "Aries", "Mars"),
    ("Gemini", 5, "Gemini", "Jupiter"), ("Pisces", 25, "Scorpio", "Mars"),
])
def test_decans_in_both_systems(sign, degree, triplicity, face):
    d = decan(lon(sign, degree))
    assert (d["triplicity_sign"], d["face_ruler"]) == (triplicity, face)


# --- Sabian numbering -----------------------------------------------------------

@pytest.mark.parametrize("position,label,index", [
    (lon("Leo", 17, 32), "Leo 18", 138),
    (lon("Leo", 17, 0, 0), "Leo 17", 137),
    (lon("Leo", 17, 0, 1), "Leo 18", 138),
    (lon("Aries", 0, 0, 0), "Aries 1", 1),
    (lon("Aries", 0, 0, 30), "Aries 1", 1),
    (lon("Pisces", 29, 59, 59), "Pisces 30", 360),
])
def test_sabian_round_up_convention(position, label, index):
    s = sabian_degree(position)
    assert (s["label"], s["index"]) == (label, index)


def test_every_technique_documents_its_convention():
    assert {"degree_theory", "critical", "sabian", "anaretic", "initial", "phase", "decan"} <= set(CONVENTIONS)


# --- degree layer in readings ---------------------------------------------------

def test_point_reading_includes_degree_layer_without_replacing_sign():
    chart = app_module.build_natal({"date": "1995-06-15", "time": "14:30", "latitude": 49.14, "longitude": 9.21})
    venus = next(b for b in chart["bodies"] if b["id"] == "venus")
    reading = chart["readings"]["items"]["venus"]
    keys = [s["key"] for s in reading["sections"]]
    assert keys == ["represents", "sign", "house", "degree", "combined", "everyday"]
    degree_text = " ".join(next(s for s in reading["sections"] if s["key"] == "degree")["paragraphs"])
    assert venus["formatted_precise"] in degree_text
    assert venus["degrees"]["degree_theory"]["sign"] in degree_text
    assert venus["degrees"]["sabian"]["label"] in degree_text
    assert reading["title"] == f"Venus in {venus['sign']}"


def test_degree_readings_differ_for_different_degrees_in_the_same_sign():
    from interpretations.degree_readings import degree_layers
    base = {"name": "Venus", "sign": "Leo"}
    at_17 = dict(base, degrees=degree_profile(lon("Leo", 17, 32)))
    at_12 = dict(base, degrees=degree_profile(lon("Leo", 12, 5)))
    text_17 = [l["text"] for l in degree_layers(at_17)]
    text_12 = [l["text"] for l in degree_layers(at_12)]
    assert text_17 != text_12
    assert whole_degree(lon("Leo", 17, 32)) == 17
