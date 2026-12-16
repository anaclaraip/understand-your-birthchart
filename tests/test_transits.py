"""
Transits: positions for the real current moment, aspects and their
applying/separating status checked by moving time forward, exact hits
checked against the ephemeris, retrograde passes, and relationship
activations kept apart from individual ones.
"""

from datetime import datetime, timedelta, timezone

import pytest

import app as app_module
import transits
from chart import angular_distance, julian_day_utc, positions_at

A = {"date": "1995-06-15", "time": "14:30", "latitude": 49.1427, "longitude": 9.2109, "name": "Alex"}
B = {"date": "1993-11-02", "time": "07:05", "latitude": -23.55, "longitude": -46.63, "name": "Sam"}
MOMENT = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def client():
    return app_module.app.test_client()


@pytest.fixture(scope="module")
def natal():
    return app_module.build_natal(A, readings=False)


def test_sky_uses_the_current_moment(client):
    before = datetime.now(timezone.utc)
    data = client.get("/api/sky").json
    stamp = datetime.strptime(data["at"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
    assert abs((stamp - before).total_seconds()) < 120
    sun = next(b for b in data["bodies"] if b["id"] == "sun")
    expected = positions_at(julian_day_utc(datetime.now(timezone.utc)), {"sun"})["sun"][0]
    assert sun["longitude"] == pytest.approx(expected, abs=0.01)


def test_sky_on_a_chosen_date_differs(client):
    one = client.get("/api/sky?at=2026-01-01T00:00Z").json
    two = client.get("/api/sky?at=2026-07-01T00:00Z").json
    assert one["bodies"][0]["sign"] == "Capricorn" and two["bodies"][0]["sign"] == "Cancer"
    assert client.get("/api/sky?at=not-a-date").status_code == 400


def test_transit_orbs_and_phase_are_correct(natal):
    result = transits.transits_at(MOMENT, natal, with_windows=False)
    assert result["transits"]
    jd = julian_day_utc(MOMENT)
    points = {p["id"]: p for p in natal["bodies"] + natal["angles"]}
    for t in result["transits"]:
        now = positions_at(jd, {t["body"]})[t["body"]][0]
        separation = angular_distance(now, points[t["natal_id"]]["longitude"])
        assert t["orb_exact"] == pytest.approx(abs(separation - t["exact_angle"]), abs=1e-6)
        # Applying/separating: move time forward a little and see if the orb shrank.
        step = 0.01 if t["body"] == "moon" else 0.05
        later = positions_at(jd + step, {t["body"]})[t["body"]][0]
        later_orb = abs(angular_distance(later, points[t["natal_id"]]["longitude"]) - t["exact_angle"])
        if abs(later_orb - t["orb_exact"]) > 1e-6:
            assert t["phase"] == ("applying" if later_orb < t["orb_exact"] else "separating"), t["id"]


def test_influence_window_edges_are_at_the_orb(natal):
    result = transits.transits_at(MOMENT, natal)
    checked = 0
    for t in result["transits"]:
        if t["body"] == "moon" or not (t["window"]["start"] and t["window"]["end"]):
            continue
        for edge in (t["window"]["start"], t["window"]["end"]):
            moment = datetime.strptime(edge, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            position = positions_at(julian_day_utc(moment), {t["body"]})[t["body"]][0]
            gap = abs(transits.signed_gap(position, t["target_longitude"]))
            assert gap == pytest.approx(t["allowed_orb"], abs=0.02), (t["id"], edge, gap)
        checked += 1
    assert checked > 3


def test_timeline_exact_hits_are_exact(natal):
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    result = transits.timeline(natal, start, start + timedelta(days=365))
    points = {p["id"]: p for p in natal["bodies"] + natal["angles"]}
    hits = 0
    for item in result["transits"]:
        for one in item["passes"]:
            for hit in one["exact"]:
                moment = datetime.strptime(hit["when"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
                position = positions_at(julian_day_utc(moment), {item["body"]})[item["body"]][0]
                angle = {a[0]: a[1] for a in transits.TRANSIT_ASPECTS}[item["aspect"]]
                orb = abs(angular_distance(position, points[item["natal_id"]]["longitude"]) - angle)
                # Within a minute of exact: under 0.05° even for the fastest bodies.
                assert orb < 0.05, (item["id"], hit, orb)
                hits += 1
    assert hits > 20
    assert all(e["kind"] in ("station", "ingress", "house") for e in result["events"])


def test_retrograde_transits_show_multiple_passes():
    """A natal point placed where Jupiter stations: Jupiter must cross it three times."""
    # Jupiter stations retrograde on 2026-12-13 (approx). Find its longitude
    # a month later (during the retrograde) and put a fake natal Sun there.
    start = datetime(2026, 6, 1, tzinfo=timezone.utc)
    events = transits.timeline(app_module.build_natal(A, readings=False), start, start + timedelta(days=700))["events"]
    stations = [e for e in events if e["body"] == "jupiter" and e["kind"] == "station"]
    assert len(stations) >= 2
    retro = datetime.strptime(stations[0]["when"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
    direct = datetime.strptime(stations[1]["when"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
    middle = retro + (direct - retro) / 2
    target = positions_at(julian_day_utc(middle), {"jupiter"})["jupiter"][0]
    fake = {"input": {"time_known": False}, "houses": [], "angles": [],
            "bodies": [{"id": "sun", "name": "Sun", "longitude": target, "formatted": "x"}]}
    result = transits.timeline(fake, start, start + timedelta(days=700))
    conj = next(t for t in result["transits"] if t["id"] == "t.jupiter~n.sun~conjunction")
    exact = [h for p in conj["passes"] for h in p["exact"]]
    assert len(exact) == 3
    assert [h["retrograde"] for h in exact] == [False, True, False]


def test_timeline_limits(client):
    response = client.post("/api/transits/timeline",
                           json={"person": A, "start": "2026-01-01T00:00Z", "end": "2030-01-01T00:00Z"})
    assert response.status_code == 400


def test_house_transits_need_a_birth_time(client):
    data = client.post("/api/transits", json={"person": dict(A, time=None, time_known=False)}).json
    assert data["house_positions"] == []
    assert "unknown" in data["house_lines"][0]
    timed = client.post("/api/transits", json={"person": A}).json
    assert len(timed["house_positions"]) >= 10


def test_relationship_transits_separate_individual_and_shared(client):
    data = client.post("/api/relationship-transits", json={"a": A, "b": B, "at": "2026-12-16T12:00Z"}).json
    activations = data["activations"]
    a_ids = {t["id"] for t in data["a"]["transits"] if t["body"] != "moon"}
    b_ids = {t["id"] for t in data["b"]["transits"] if t["body"] != "moon"}
    synastry = {s["id"]: s for s in data["synastry_aspects"]}
    for hit in activations["synastry"]:
        contact = synastry[hit["contact_id"]]
        for tid in hit["transits_a"]:
            assert tid in a_ids and f"~n.{contact['a_id']}~" in tid
        for tid in hit["transits_b"]:
            assert tid in b_ids and f"~n.{contact['b_id']}~" in tid
        if hit["both_ends"]:
            bodies_a = {t.split("~")[0] for t in hit["transits_a"]}
            bodies_b = {t.split("~")[0] for t in hit["transits_b"]}
            assert bodies_a & bodies_b
    for shared in activations["shared_points"]:
        a_point = shared["transit_a"].split("~n.")[1].split("~")[0]
        b_point = shared["transit_b"].split("~n.")[1].split("~")[0]
        assert not any(s["a_id"] == a_point and s["b_id"] == b_point for s in data["synastry_aspects"])
    text = str(data["relationship"]).lower()
    for word in ("will break up", "will marry", "will get together", "destined"):
        assert word not in text


def test_transits_work_on_a_fresh_thread_after_a_cached_chart(client):
    """Regression: the ephemeris path is per thread; a cached natal chart must
    not leave a new request thread unable to read Chiron's data file."""
    import threading
    client.post("/api/chart", json=A)          # fills the cache on this thread
    outcome = {}

    def request_on_new_thread():
        outcome["status"] = app_module.app.test_client().post("/api/transits", json={"person": A}).status_code

    worker = threading.Thread(target=request_on_new_thread)
    worker.start()
    worker.join()
    assert outcome["status"] == 200
