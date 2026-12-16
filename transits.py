"""
transits.py — the moving sky against a natal chart. Calculation only.

Three questions, all answered from the ephemeris rather than tables:

  1. Right now (or at any chosen moment): which transiting bodies aspect
     which natal points, how close, applying or separating, retrograde or
     direct, and over what window the aspect stays within orb.
  2. Over a date range: when each transit begins (enters orb), when it is
     exact (possibly several times, because of retrograde motion), and when
     it ends; plus sky events: ingresses into signs, stations, and
     transiting bodies entering natal houses.
  3. For two people: which transits touch each chart, and which of those
     also touch a synastry contact between them.

Method for (2): every transiting body is sampled once a day. For each
natal target and aspect, the signed distance from exactness is checked at
each sample; runs where it stays inside the orb are passes, a sign change
inside a run is an exact hit, and every edge and hit is refined by
bisection to within a minute or two.
"""

from datetime import timedelta

from chart import (BODIES, SIGNS, assign_house, datetime_from_julian_day, format_dms, julian_day_utc,
                   normalise, positions_at, split_position)

# Bodies that transit. The Moon is included for "now" but left out of the
# timeline: it aspects every natal point every month, which would bury the
# transits that matter.
TRANSITING = ["sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn",
              "uranus", "neptune", "pluto", "chiron", "north_node"]
TIMELINE_BODIES = [b for b in TRANSITING if b != "moon"]
SLOW = {"jupiter", "saturn", "uranus", "neptune", "pluto", "chiron", "north_node"}

# Orbs for transits, by the transiting body. Tighter than natal orbs:
# a transit is a moment in time, and its window is what we display.
TRANSIT_ORBS = {
    "sun": 2, "moon": 1, "mercury": 2, "venus": 2, "mars": 2, "jupiter": 2, "saturn": 2,
    "uranus": 1.5, "neptune": 1.5, "pluto": 1.5, "chiron": 1, "north_node": 1,
}
TRANSIT_ASPECTS = [("Conjunction", 0, "☌"), ("Opposition", 180, "☍"), ("Square", 90, "□"),
                   ("Trine", 120, "△"), ("Sextile", 60, "⚹")]
MINOR_TRANSIT_ASPECTS = [("Quincunx", 150, "⚻")]
MINOR_ORB_FACTOR = 0.5

# Natal targets: every body and the four angles. South Node, Descendant and
# IC only take conjunctions (anything else repeats an aspect to their partner).
MIRROR_TARGETS = {"south_node", "descendant", "imum_coeli"}
BODY_NAMES = {key: (name, glyph) for key, name, _id, glyph in BODIES}

# How far to look either side of a moment when measuring one transit's window.
WINDOW_LIMIT_DAYS = {"moon": 3, "sun": 10, "mercury": 60, "venus": 60, "mars": 120,
                     "jupiter": 400, "saturn": 500, "uranus": 900, "neptune": 900,
                     "pluto": 900, "chiron": 900, "north_node": 200}
WINDOW_STEP_DAYS = {"moon": 1 / 24, "sun": 0.25, "mercury": 0.25, "venus": 0.25, "mars": 0.5}
MAX_TIMELINE_DAYS = 800
REFINE_DAYS = 1 / 1440  # one minute


def signed_gap(longitude, target):
    """Signed distance from target, in (-180, 180]. Zero when exact."""
    return (longitude - target + 180) % 360 - 180


def targets_for(natal_longitude, angle):
    """The longitudes where an aspect of `angle` to a natal point is exact."""
    if angle in (0, 180):
        return [normalise(natal_longitude + angle)]
    return [normalise(natal_longitude + angle), normalise(natal_longitude - angle)]


def natal_targets(chart):
    return [p for p in chart["bodies"] + chart["angles"]]


def aspects_allowed(target_id, include_minor):
    table = TRANSIT_ASPECTS + (MINOR_TRANSIT_ASPECTS if include_minor else [])
    if target_id in MIRROR_TARGETS:
        return [a for a in table if a[0] == "Conjunction"]
    if target_id in ("ascendant", "midheaven", "north_node"):
        # Their opposition is a conjunction to the mirror point, reported there.
        return [a for a in table if a[0] != "Opposition"]
    return table


def orb_for(body, aspect_name):
    orb = TRANSIT_ORBS[body]
    return orb * MINOR_ORB_FACTOR if aspect_name in dict((a[0], 1) for a in MINOR_TRANSIT_ASPECTS) else orb


def _longitude(body, julian_day):
    return positions_at(julian_day, {body})[body]


def _bisect(function, low, high, tolerance=REFINE_DAYS):
    """Find where function changes sign between low and high (it must)."""
    f_low = function(low)
    while high - low > tolerance:
        middle = (low + high) / 2
        f_middle = function(middle)
        if (f_middle > 0) == (f_low > 0):
            low, f_low = middle, f_middle
        else:
            high = middle
    return (low + high) / 2


def _when(julian_day):
    return datetime_from_julian_day(julian_day).strftime("%Y-%m-%dT%H:%MZ")


def _day(julian_day):
    return datetime_from_julian_day(julian_day).strftime("%Y-%m-%d")


# --------------------------------------------------------------------------
# 1. Transits at one moment
# --------------------------------------------------------------------------

def influence_window(body, target, orb, julian_day):
    """
    The stretch around `julian_day` in which the transit stays within orb,
    found by stepping out each way and refining each edge. Returns
    (start, end, start_found, end_found): an edge is not found if the transit
    is still in orb at the search limit (very slow, or stationary, planets).
    """
    step = WINDOW_STEP_DAYS.get(body, 1.0)
    limit = WINDOW_LIMIT_DAYS[body]

    def inside(jd):
        return abs(signed_gap(_longitude(body, jd)[0], target)) - orb

    edges = []
    for direction in (-1, 1):
        cursor, found = julian_day, False
        while abs(cursor - julian_day) < limit:
            following = cursor + direction * step
            if inside(following) > 0:
                edge = _bisect(inside, min(cursor, following), max(cursor, following))
                edges.append((edge, True))
                found = True
                break
            cursor = following
        if not found:
            edges.append((cursor, False))
    (start, start_found), (end, end_found) = edges
    return start, end, start_found, end_found


def transits_at(moment, natal_chart, include_minor=False, with_windows=True):
    """Every transit to the natal chart in orb at this moment."""
    julian_day = julian_day_utc(moment)
    sky = positions_at(julian_day, set(TRANSITING))
    natal = natal_targets(natal_chart)
    houses = natal_chart["houses"]
    found = []
    for body in TRANSITING:
        if body not in sky:
            continue  # e.g. Chiron outside its data file's range
        longitude, speed = sky[body]
        for point in natal:
            for name, angle, glyph in aspects_allowed(point["id"], include_minor):
                orb = orb_for(body, name)
                for target in targets_for(point["longitude"], angle):
                    gap = signed_gap(longitude, target)
                    if abs(gap) > orb:
                        continue
                    # Moving towards the target (gap shrinking) means applying.
                    applying = (gap < 0 and speed > 0) or (gap > 0 and speed < 0)
                    item = {
                        "id": f"t.{body}~n.{point['id']}~{name.lower()}",
                        "body": body,
                        "body_name": BODY_NAMES[body][0],
                        "body_glyph": BODY_NAMES[body][1],
                        "natal_id": point["id"],
                        "natal_name": point["name"],
                        "aspect": name,
                        "glyph": glyph,
                        "exact_angle": angle,
                        "transit_longitude": longitude,
                        "transit_position": split_position(longitude)["formatted"],
                        "natal_longitude": point["longitude"],
                        "natal_position": point["formatted"],
                        "orb_exact": abs(gap),
                        "orb": round(abs(gap), 2),
                        "orb_formatted": format_dms(abs(gap)),
                        "allowed_orb": orb,
                        "phase": "applying" if applying else "separating",
                        "retrograde": speed < 0,
                        "speed": speed,
                        "slow": body in SLOW,
                        "target_longitude": target,
                    }
                    if with_windows:
                        start, end, start_found, end_found = influence_window(body, target, orb, julian_day)
                        item["window"] = {
                            "start": _when(start) if start_found else None,
                            "end": _when(end) if end_found else None,
                            "start_bound": _when(start), "end_bound": _when(end),
                            "days": round(end - start, 1),
                        }
                    found.append(item)
    found.sort(key=lambda t: (not t["slow"], t["orb_exact"]))

    transit_houses = []
    if natal_chart["input"]["time_known"] and houses:
        for body in TRANSITING:
            if body in sky:
                transit_houses.append({"body": body, "body_name": BODY_NAMES[body][0],
                                       "house": assign_house(sky[body][0], houses)})
    return {"julian_day": julian_day, "transits": found, "house_positions": transit_houses}


# --------------------------------------------------------------------------
# 2. Timeline over a date range
# --------------------------------------------------------------------------

def _sample(start_jd, end_jd, step=1.0):
    days = []
    cursor = start_jd
    while cursor <= end_jd + 1e-9:
        days.append(cursor)
        cursor += step
    samples = {body: [] for body in TIMELINE_BODIES}
    for jd in days:
        positions = positions_at(jd, set(TIMELINE_BODIES))
        for body in TIMELINE_BODIES:
            samples[body].append(positions.get(body))
    return days, samples


def _passes(body, days, series, target, orb):
    """Contiguous in-orb runs for one target, each with its exact hits."""
    runs = []
    gaps = [signed_gap(value[0], target) if value else None for value in series]
    index = 0
    count = len(days)
    while index < count:
        if gaps[index] is None or abs(gaps[index]) > orb:
            index += 1
            continue
        begin = index
        while index + 1 < count and gaps[index + 1] is not None and abs(gaps[index + 1]) <= orb:
            index += 1
        end = index
        runs.append((begin, end))
        index += 1

    def outside(jd):
        return abs(signed_gap(_longitude(body, jd)[0], target)) - orb

    def gap_at(jd):
        return signed_gap(_longitude(body, jd)[0], target)

    result = []
    for begin, end in runs:
        start_open = begin == 0
        end_open = end == count - 1
        start = days[begin] if start_open else _bisect(outside, days[begin - 1], days[begin])
        finish = days[end] if end_open else _bisect(outside, days[end], days[end + 1])
        hits = []
        for i in range(max(begin - 1, 0), min(end + 1, count - 1)):
            g1, g2 = gaps[i], gaps[i + 1]
            if g1 is None or g2 is None:
                continue
            if g1 == 0:
                hits.append(days[i])
            elif (g1 < 0) != (g2 < 0) and abs(g1 - g2) < 180:
                hits.append(_bisect(gap_at, days[i], days[i + 1]))
        retro_flags = [_longitude(body, h)[1] < 0 for h in hits]
        result.append({
            "start": _when(start), "end": _when(finish),
            "start_open": start_open, "end_open": end_open,
            "exact": [{"when": _when(h), "retrograde": r} for h, r in zip(hits, retro_flags)],
            "start_jd": start, "end_jd": finish,
        })
    return result


def timeline(natal_chart, start, end, include_minor=False):
    """
    Transits to a natal chart between two datetimes, grouped by transit, each
    with one or more passes. Plus sky events in the same range.
    """
    start_jd, end_jd = julian_day_utc(start), julian_day_utc(end)
    if end_jd - start_jd > MAX_TIMELINE_DAYS:
        raise ValueError(f"The timeline can cover at most {MAX_TIMELINE_DAYS} days.")
    if end_jd <= start_jd:
        raise ValueError("The end date must be after the start date.")
    days, samples = _sample(start_jd, end_jd)
    natal = natal_targets(natal_chart)
    transits = []
    for body in TIMELINE_BODIES:
        series = samples[body]
        if not any(series):
            continue
        for point in natal:
            for name, angle, glyph in aspects_allowed(point["id"], include_minor):
                orb = orb_for(body, name)
                passes = []
                for target in targets_for(point["longitude"], angle):
                    passes += _passes(body, days, series, target, orb)
                if not passes:
                    continue
                passes.sort(key=lambda p: p["start_jd"])
                transits.append({
                    "id": f"t.{body}~n.{point['id']}~{name.lower()}",
                    "body": body, "body_name": BODY_NAMES[body][0], "body_glyph": BODY_NAMES[body][1],
                    "natal_id": point["id"], "natal_name": point["name"], "natal_position": point["formatted"],
                    "aspect": name, "glyph": glyph, "allowed_orb": orb, "slow": body in SLOW,
                    "passes": [{k: v for k, v in p.items() if not k.endswith("_jd")} for p in passes],
                    "start": passes[0]["start"], "end": passes[-1]["end"],
                    "exact_count": sum(len(p["exact"]) for p in passes),
                })
    transits.sort(key=lambda t: t["start"])
    return {
        "start": _when(start_jd), "end": _when(end_jd),
        "transits": transits,
        "events": sky_events(days, samples, natal_chart),
    }


def sky_events(days, samples, natal_chart=None):
    """Ingresses into signs, stations, and (with a timed natal chart) house ingresses."""
    events = []
    houses = natal_chart["houses"] if natal_chart and natal_chart["input"]["time_known"] else None
    for body in TIMELINE_BODIES:
        series = samples[body]
        for i in range(len(days) - 1):
            first, second = series[i], series[i + 1]
            if not first or not second:
                continue
            if body != "north_node" and (first[1] < 0) != (second[1] < 0):
                moment = _bisect(lambda jd: _longitude(body, jd)[1], days[i], days[i + 1])
                position = split_position(_longitude(body, moment)[0])
                events.append({"kind": "station", "body": body, "body_name": BODY_NAMES[body][0],
                               "when": _when(moment),
                               "direction": "retrograde" if second[1] < 0 else "direct",
                               "position": position["formatted"]})
            sign_a, sign_b = int(first[0] // 30), int(second[0] // 30)
            if sign_a != sign_b:
                boundary = (max(sign_a, sign_b) * 30) if abs(sign_a - sign_b) == 1 else 0
                moment = _bisect(lambda jd: signed_gap(_longitude(body, jd)[0], boundary), days[i], days[i + 1])
                events.append({"kind": "ingress", "body": body, "body_name": BODY_NAMES[body][0],
                               "when": _when(moment), "sign": SIGNS[sign_b],
                               "retrograde": second[1] < 0})
            if houses and body in SLOW | {"mars"}:
                house_a, house_b = assign_house(first[0], houses), assign_house(second[0], houses)
                if house_a != house_b:
                    events.append({"kind": "house", "body": body, "body_name": BODY_NAMES[body][0],
                                   "when": _when(days[i + 1]), "house": house_b,
                                   "retrograde": second[1] < 0})
    events.sort(key=lambda e: e["when"])
    return events


def sky_summary(moment):
    """Each body's position now, with its next ingress and next station within a year."""
    julian_day = julian_day_utc(moment)
    days, samples = _sample(julian_day, julian_day + 400)
    upcoming = sky_events(days, samples)
    now = positions_at(julian_day, set(TRANSITING))
    bodies = []
    for body in TRANSITING:
        if body not in now:
            continue
        longitude, speed = now[body]
        position = split_position(longitude)
        next_ingress = next((e for e in upcoming if e["body"] == body and e["kind"] == "ingress"), None)
        next_station = next((e for e in upcoming if e["body"] == body and e["kind"] == "station"), None)
        bodies.append({
            "id": body, "name": BODY_NAMES[body][0], "glyph": BODY_NAMES[body][1],
            "longitude": longitude, "speed": speed, "retrograde": speed < 0,
            "kind": "node" if "node" in body else "planet",
            **position,
            "next_ingress": next_ingress, "next_station": next_station,
        })
    return {"julian_day": julian_day, "bodies": bodies}


def window_dates(moment, before_days, after_days):
    return moment - timedelta(days=before_days), moment + timedelta(days=after_days)


# --------------------------------------------------------------------------
# 3. Relationship transits
# --------------------------------------------------------------------------

def relationship_activations(transits_a, transits_b, synastry_aspects):
    """
    Sort current transits into three groups, so it's always clear what a
    transit touches:

      individual_a / individual_b: a transit to one person's chart only;
      synastry: a transit to a point that is part of a synastry contact
          (with `both_ends` when it touches both points of that contact);
      shared_points: the same transiting body aspecting points in both
          charts at once, with no synastry contact between those points.
    """
    # The Moon touches every point within a month, so it would bury the
    # slower transits that actually describe a period. Left out here.
    transits_a = [t for t in transits_a if t["body"] != "moon"]
    transits_b = [t for t in transits_b if t["body"] != "moon"]
    by_point_a, by_point_b = {}, {}
    for t in transits_a:
        by_point_a.setdefault(t["natal_id"], []).append(t)
    for t in transits_b:
        by_point_b.setdefault(t["natal_id"], []).append(t)

    synastry_hits = []
    involved = set()
    for contact in synastry_aspects:
        hits_a = by_point_a.get(contact["a_id"], [])
        hits_b = by_point_b.get(contact["b_id"], [])
        if not hits_a and not hits_b:
            continue
        bodies_a = {t["body"] for t in hits_a}
        bodies_b = {t["body"] for t in hits_b}
        synastry_hits.append({
            "contact_id": contact["id"],
            "contact": contact,
            "transits_a": [t["id"] for t in hits_a],
            "transits_b": [t["id"] for t in hits_b],
            "both_ends": bool(bodies_a & bodies_b),
            "same_body": sorted(bodies_a & bodies_b),
            "slow": any(t["slow"] for t in hits_a + hits_b),
        })
        involved |= {("a", t["id"]) for t in hits_a} | {("b", t["id"]) for t in hits_b}
    synastry_hits.sort(key=lambda h: (not h["both_ends"], not h["slow"], h["contact"]["orb_exact"]))

    linked_pairs = {(c["a_id"], c["b_id"]) for c in synastry_aspects}
    shared = []
    for ta in transits_a:
        for tb in transits_b:
            if ta["body"] != tb["body"] or (ta["natal_id"], tb["natal_id"]) in linked_pairs:
                continue
            if ta["natal_id"] in MIRROR_TARGETS or tb["natal_id"] in MIRROR_TARGETS:
                continue
            shared.append({"body": ta["body"], "transit_a": ta["id"], "transit_b": tb["id"],
                           "slow": ta["slow"]})
    shared.sort(key=lambda s: not s["slow"])

    return {
        "individual_a": [t["id"] for t in transits_a],
        "individual_b": [t["id"] for t in transits_b],
        "synastry": synastry_hits,
        "shared_points": shared,
        "in_synastry": sorted(f"{owner}:{tid}" for owner, tid in involved),
    }
