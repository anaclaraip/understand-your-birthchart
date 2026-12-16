"""
synastry.py — comparing two natal charts. Calculation only, no words.

Both charts are calculated independently by chart.calculate_chart (so each
uses its own place, time zone and house system), then compared here:

  1. inter-chart aspects: A's points against B's points, with synastry orbs;
  2. house overlays: where A's points fall in B's houses, and B's in A's.
     Each direction uses the *receiving* person's house cusps, and exists
     only if that person's birth time is known;
  3. degree connections: near-exact contacts, shared degree numbers, and
     contacts to emphasised degrees, each labelled with what it is.

The relationship type is deliberately absent from this file. It changes
the words, never the numbers.
"""

from chart import assign_house, cross_aspects, find_aspect, format_dms

# Synastry orbs are tighter than natal ones: two full charts give about 200
# possible contacts, and wide orbs would make everything look "connected".
SYNASTRY_ORBS = {
    "Conjunction": 6, "Opposition": 6, "Trine": 5, "Square": 5, "Sextile": 4,
    "Quincunx": 2, "Semisextile": 1.5, "Sesquiquadrate": 1.5, "Semisquare": 1.5,
}
LUMINARIES = {"sun", "moon"}
LUMINARY_BONUS = 2
# Nodes, Chiron and the angles are sensitive points rather than bodies.
SENSITIVE_POINTS = {"north_node", "south_node", "chiron", "ascendant", "midheaven", "descendant", "imum_coeli"}
SENSITIVE_ORB_CAP = 4
GENERATIONAL = {"uranus", "neptune", "pluto"}
PERSONAL = {"sun", "moon", "mercury", "venus", "mars"}
ANGLES = {"ascendant", "midheaven", "descendant", "imum_coeli"}

# An aspect to a mirror point is already an aspect to its partner. We keep
# only conjunctions to the mirror ("lands on their Descendant") and drop the
# partner's opposition, which says the same thing.
MIRROR_OF = {"descendant": "ascendant", "imum_coeli": "midheaven", "south_node": "north_node"}

NEAR_EXACT_ORB = 1.0     # degrees
EXACT_ORB = 1 / 6        # 10 arcminutes
# Over twelve hours either side of noon, for people whose birth time is unknown.
HALF_DAY = 0.5


def synastry_orb(aspect_name, _base_orb, first, second):
    orb = SYNASTRY_ORBS[aspect_name]
    if first["id"] in LUMINARIES or second["id"] in LUMINARIES:
        orb += LUMINARY_BONUS
    if first["id"] in SENSITIVE_POINTS or second["id"] in SENSITIVE_POINTS:
        orb = min(orb, SENSITIVE_ORB_CAP)
    return orb


def points_of(chart):
    return list(chart["bodies"]) + list(chart["angles"])


def owned_id(owner, point_id):
    """'a', 'venus' -> 'a.venus'. Unique across both charts."""
    return f"{owner}.{point_id}"


def _keep(aspect):
    for point_id in (aspect["from_id"], aspect["to_id"]):
        if point_id in MIRROR_OF and aspect["aspect"] != "Conjunction":
            return False
        if point_id in MIRROR_OF.values() and aspect["aspect"] == "Opposition":
            return False
    return True


def _holds_all_day(aspect, a, b, a_unknown, b_unknown):
    """
    For a person with no birth time, positions are for noon. Check the
    aspect still holds twelve hours either side, moving each body by its
    daily speed (accurate to well under 0.1° even for the Moon).
    """
    if not (a_unknown or b_unknown):
        return True
    for shift in (-HALF_DAY, HALF_DAY):
        moved_a = dict(a, longitude=a["longitude"] + (a.get("speed", 0) * shift if a_unknown else 0))
        moved_b = dict(b, longitude=b["longitude"] + (b.get("speed", 0) * shift if b_unknown else 0))
        check = find_aspect(moved_a, moved_b, True, synastry_orb)
        if not check or check["aspect"] != aspect["aspect"]:
            return False
    return True


def inter_aspects(chart_a, chart_b, include_minor=False):
    a_points, b_points = points_of(chart_a), points_of(chart_b)
    a_unknown = not chart_a["input"]["time_known"]
    b_unknown = not chart_b["input"]["time_known"]
    a_by_id = {p["id"]: p for p in a_points}
    b_by_id = {p["id"]: p for p in b_points}

    result = []
    for aspect in cross_aspects(a_points, b_points, synastry_orb, include_minor):
        if not _keep(aspect):
            continue
        a, b = a_by_id[aspect["from_id"]], b_by_id[aspect["to_id"]]
        both_generational = a["id"] in GENERATIONAL and b["id"] in GENERATIONAL
        result.append({
            **aspect,
            "id": f"{owned_id('a', a['id'])}~{owned_id('b', b['id'])}",
            "a_id": a["id"],
            "b_id": b["id"],
            "a_position": a["formatted"],
            "b_position": b["formatted"],
            "a_position_precise": a["formatted_precise"],
            "b_position_precise": b["formatted_precise"],
            "a_longitude": a["longitude"],
            "b_longitude": b["longitude"],
            "personal": a["id"] in PERSONAL or b["id"] in PERSONAL,
            # Two people born a few years apart share their outer planets,
            # so these contacts describe a generation, not the relationship.
            "generational": both_generational,
            "near_exact": aspect["orb_exact"] <= NEAR_EXACT_ORB,
            "certainty": "certain" if _holds_all_day(aspect, a, b, a_unknown, b_unknown) else "uncertain",
        })
    return result


def house_overlays(giver_chart, receiver_chart, giver, receiver):
    """
    Which of the receiver's houses each of the giver's points falls in.
    Uses the receiver's cusps; impossible without the receiver's birth time.
    """
    if not receiver_chart["input"]["time_known"]:
        return {"available": False, "giver": giver, "receiver": receiver, "items": []}
    houses = receiver_chart["houses"]
    items = []
    for point in points_of(giver_chart):
        if point["id"] in ("descendant", "imum_coeli", "south_node"):
            continue  # always opposite a point already listed
        items.append({
            "id": f"overlay.{giver}.{point['id']}",
            "point_id": point["id"],
            "owned_id": owned_id(giver, point["id"]),
            "name": point["name"],
            "position": point["formatted"],
            "house": assign_house(point["longitude"], houses),
            # The giver's own uncertainty carries over: if their Moon's sign
            # is uncertain, so is the house it lands in.
            "uncertain": bool(point.get("sign_uncertain")),
        })
    return {"available": True, "giver": giver, "receiver": receiver, "items": items}


def degree_connections(chart_a, chart_b, aspects):
    """
    Degree-level links, each tagged with its kind so nothing coincidental is
    passed off as an aspect:

      near_exact: real aspects within 1° (exact if within 10').
      shared_degree: the same whole degree number in both charts. Only
          meaningful under degree theory, unless the two points also form a
          real aspect, which is reported with it.
      emphasised_degree: a real near-exact contact in which one point sits
          on a critical, anaretic or initial degree.
    """
    near_exact = [
        {"aspect_id": a["id"], "orb_exact": a["orb_exact"], "orb_formatted": a["orb_formatted"],
         "exact": a["orb_exact"] <= EXACT_ORB}
        for a in aspects if a["near_exact"]
    ]

    aspect_by_pair = {(a["a_id"], a["b_id"]): a for a in aspects}
    core = PERSONAL | {"jupiter", "saturn", "ascendant", "midheaven", "north_node", "chiron"}
    shared = []
    for a in points_of(chart_a):
        if a["id"] not in core:
            continue
        for b in points_of(chart_b):
            if b["id"] not in core or a["degree"] != b["degree"]:
                continue
            aspect = aspect_by_pair.get((a["id"], b["id"]))
            sign_distance = abs(a["sign_index"] - b["sign_index"]) % 12
            shared.append({
                "a_id": a["id"], "b_id": b["id"], "degree": a["degree"],
                "a_position": a["formatted"], "b_position": b["formatted"],
                "degree_theory_sign": a["degrees"]["degree_theory"]["sign"] if "degrees" in a else None,
                "aspect_id": aspect["id"] if aspect else None,
                "aspect": aspect["aspect"] if aspect else None,
                "sign_distance": min(sign_distance, 12 - sign_distance),
            })

    emphasised = []
    for aspect in aspects:
        if not aspect["near_exact"]:
            continue
        for owner, point_id in (("a", aspect["a_id"]), ("b", aspect["b_id"])):
            point = next(p for p in points_of(chart_a if owner == "a" else chart_b) if p["id"] == point_id)
            profile = point.get("degrees")
            if not profile:
                continue
            kinds = [kind for kind, on in (("critical", profile["critical"]["is_critical"]),
                                           ("anaretic", profile["anaretic"]),
                                           ("initial", profile["initial"])) if on]
            if kinds:
                emphasised.append({"aspect_id": aspect["id"], "owner": owner, "point_id": point_id,
                                   "position": point["formatted"], "kinds": kinds})

    return {"near_exact": near_exact, "shared_degree": shared, "emphasised_degree": emphasised}


def compare(chart_a, chart_b, include_minor=False):
    """The full synastry calculation for two already-calculated charts."""
    aspects = inter_aspects(chart_a, chart_b, include_minor)
    limitations = []
    for owner, other, chart in (("a", "b", chart_a), ("b", "a", chart_b)):
        if not chart["input"]["time_known"]:
            limitations.append({
                "code": f"time_unknown_{owner}",
                "owner": owner,
                "message_key": "time_unknown",
            })
    return {
        "aspects": aspects,
        "overlays": {
            "a_in_b": house_overlays(chart_a, chart_b, "a", "b"),
            "b_in_a": house_overlays(chart_b, chart_a, "b", "a"),
        },
        "degree_connections": degree_connections(chart_a, chart_b, aspects),
        "limitations": limitations,
        "orbs": {"table": SYNASTRY_ORBS, "luminary_bonus": LUMINARY_BONUS,
                 "sensitive_point_cap": SENSITIVE_ORB_CAP},
    }


__all__ = ["compare", "inter_aspects", "house_overlays", "degree_connections", "synastry_orb", "format_dms"]
