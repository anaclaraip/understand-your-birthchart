"""
transit_readings.py — words for transits, built from transits.py data.

Every reading names the transiting body, the natal point, the exact orb
and the window that were calculated; the content only supplies meanings.
"""

from datetime import datetime
from functools import lru_cache

from .engine import _load, content, ordinal, section, the
from .synastry_readings import possessive, verb


@lru_cache(maxsize=1)
def transit_content():
    return _load("transits.json")


def _date(stamp):
    """'2027-03-14T05:12Z' -> '14 March 2027'."""
    if not stamp:
        return None
    moment = datetime.strptime(stamp, "%Y-%m-%dT%H:%MZ")
    return f"{moment.day} {moment.strftime('%B %Y')}"


def window_sentence(window):
    text = transit_content()
    start, end = _date(window["start"]), _date(window["end"])
    if start and end:
        return text["window_full"].format(start=start, end=end, days=round(window["days"]))
    if end:
        return text["window_open_start"].format(start=_date(window["start_bound"]), end=end)
    if start:
        return text["window_open_end"].format(start=start, end=_date(window["end_bound"]))
    return text["window_open_both"]


def transit_reading(transit, natal_chart, owner_name=None, owner_key=None):
    """
    One transit to one natal chart. With owner_name the text speaks about a
    named person ('Alex's Venus'); without, to the reader ('your Venus').
    """
    text = transit_content()
    points = content()["points"]
    houses = content()["houses"]
    body = text["bodies"][transit["body"]]
    name = transit["body_name"]
    natal = next(p for p in natal_chart["bodies"] + natal_chart["angles"] if p["id"] == transit["natal_id"])
    whose = possessive(owner_name) if owner_name else "your"
    natal_label = f"{whose} {transit['natal_name']}" if owner_name else f"your natal {transit['natal_name']}"

    the_transit = [
        f"Transiting {name} is at {transit['transit_position']}"
        + (" (retrograde)" if transit["retrograde"] else "")
        + f". {natal_label[0].upper() + natal_label[1:]} is at {natal['formatted']}"
        + (f", in the {ordinal(natal['house'])} house" if natal.get("house") and natal.get("kind") != "angle" else "")
        + ".",
        f"They form a {transit['aspect'].lower()} ({transit['exact_angle']}°) with an [[orb]] of "
        f"{transit['orb_formatted']} (up to {transit['allowed_orb']}° is used for {name}).",
        text["phase"][transit["phase"]],
    ]
    if transit["retrograde"]:
        the_transit.append(text["retrograde"].format(name=name))

    moving = [f"Transiting {name} is about {body['theme']}."]
    moving.append((text["slow"] if transit["slow"] else text["fast"]).format(name=name, pace=body["pace"]))

    activated = [f"{natal_label[0].upper() + natal_label[1:]} stands for {points[transit['natal_id']]['role']}."]
    if natal.get("house") and natal.get("kind") != "angle":
        activated.append(f"It sits in the {ordinal(natal['house'])} house, the area of "
                         f"{houses[str(natal['house'])]['area']}.")
    activated.append(f"So transiting {name} {body['verb']} {points[transit['natal_id']]['role']}.")

    timing = []
    if "window" in transit:
        timing.append(window_sentence(transit["window"]))
    if transit.get("passes"):
        for index, item in enumerate(transit["passes"], start=1):
            hits = ", ".join(_date(h["when"]) + (" (retrograde)" if h["retrograde"] else "") for h in item["exact"])
            timing.append(f"Pass {index}: within orb {_date(item['start'])} to {_date(item['end'])}"
                          + (f"; exact on {hits}." if hits else "; it comes close but doesn't reach exact."))

    sections = [
        section("transit", "The transit", *the_transit),
        section("moving", f"What transiting {name} brings", *moving),
        section("activated", f"What it activates: {natal_label}", *activated),
        section("aspect", f"How a {transit['aspect'].lower()} transit works", text["aspects"][transit["aspect"]]),
        section("timing", "Timing", *timing),
        section("reflect", "To reflect on", text["reflection"].format(question=text["questions"][transit["body"]])),
    ]
    reading_id = f"{owner_key}:{transit['id']}" if owner_key else transit["id"]
    return {
        "kind": "transit",
        "id": reading_id,
        "title": f"{name} {verb(transit['aspect'])} {natal_label}",
        "subtitle": f"{transit['glyph']} orb {transit['orb_formatted']} · {transit['phase']}"
                    + (" · retrograde" if transit["retrograde"] else ""),
        "summary": f"Transiting {name} {body['verb']} {points[transit['natal_id']]['role']}.",
        "sections": [s for s in sections if s["paragraphs"]],
        "links": [],
    }


def timeline_reading(item, natal_chart):
    """A transit over time: its passes, exact dates and meaning (no 'current orb')."""
    text = transit_content()
    points = content()["points"]
    body = text["bodies"][item["body"]]
    name = item["body_name"]
    natal = next(p for p in natal_chart["bodies"] + natal_chart["angles"] if p["id"] == item["natal_id"])
    passes = []
    for index, one in enumerate(item["passes"], start=1):
        hits = ", ".join(_date(h["when"]) + (" (while retrograde)" if h["retrograde"] else "") for h in one["exact"])
        start = ("before " if one["start_open"] else "") + _date(one["start"])
        end = ("after " if one["end_open"] else "") + _date(one["end"])
        passes.append(f"Pass {index}: in orb from {start} to {end}"
                      + (f"; exact on {hits}." if hits else "; close, but not exact in this pass."))
    if item["exact_count"] > 1:
        passes.append(f"{name} reaches exact {item['exact_count']} times because of its retrograde motion: "
                      "the first pass introduces the theme, the middle one often revisits it, the last tends to settle it.")
    sections = [
        section("timing", "Dates", *passes,
                "The 'in orb' dates are the broader period of influence; the exact dates are when the "
                f"aspect is precise (orb 0°). Orb used for {name}: {item['allowed_orb']}°."),
        section("meaning", "What it means",
                f"Transiting {name} ({body['theme']}) forms a {item['aspect'].lower()} to your natal "
                f"{item['natal_name']} at {natal['formatted']}, which stands for {points[item['natal_id']]['role']}.",
                text["aspects"][item["aspect"]]),
        section("reflect", "To reflect on", text["reflection"].format(question=text["questions"][item["body"]])),
    ]
    return {
        "kind": "transit",
        "id": "timeline:" + item["id"],
        "title": f"{name} {verb(item['aspect'])} natal {item['natal_name']}",
        "subtitle": f"{item['glyph']} {_date(item['start'])} – {_date(item['end'])}"
                    + (f" · {item['exact_count']} exact hits" if item["exact_count"] > 1 else ""),
        "summary": f"Transiting {name} {body['verb']} {points[item['natal_id']]['role']}.",
        "sections": sections,
        "links": [],
    }


def house_lines(house_positions, natal_chart):
    text = transit_content()
    if not natal_chart["input"]["time_known"]:
        return [text["houses_unknown"]]
    lines = []
    for item in house_positions:
        if item["body"] == "moon":
            continue
        lines.append(text["houses"].format(
            name=item["body_name"], ordinal=ordinal(item["house"]),
            area=content()["houses"][str(item["house"])]["area"],
            theme=text["bodies"][item["body"]]["theme"]))
    return lines


# --------------------------------------------------------------------------
# Relationships
# --------------------------------------------------------------------------

def relationship_readings(activations, transits_a, transits_b, names, chart_a, chart_b):
    text = transit_content()["relationship"]
    by_id = {("a", t["id"]): t for t in transits_a} | {("b", t["id"]): t for t in transits_b}
    point_name = {
        "a": {p["id"]: p["name"] for p in chart_a["bodies"] + chart_a["angles"]},
        "b": {p["id"]: p["name"] for p in chart_b["bodies"] + chart_b["angles"]},
    }
    synastry_items = []
    for hit in activations["synastry"]:
        contact = hit["contact"]
        contact_label = (f"{possessive(names['a'])} {point_name['a'][contact['a_id']]} "
                         f"{verb(contact['aspect'])} {possessive(names['b'])} {point_name['b'][contact['b_id']]}")
        if hit["both_ends"]:
            body = hit["same_body"][0]
            body_name = by_id[("a", next(t for t in hit["transits_a"] if by_id[("a", t)]["body"] == body))]["body_name"]
            paragraph = text["synastry_both"].format(
                body=body_name, contact=contact_label, owner_a=names["a"], owner_b=names["b"],
                point_a=point_name["a"][contact["a_id"]], point_b=point_name["b"][contact["b_id"]])
        else:
            owner = "a" if hit["transits_a"] else "b"
            transit = by_id[(owner, (hit["transits_a"] or hit["transits_b"])[0])]
            theme = transit_content()["bodies"][transit["body"]]["theme"]
            paragraph = text["synastry_one"].format(
                owner=names[owner], point=transit["natal_name"], contact=contact_label,
                name_theme=f"transiting {transit['body_name']}'s theme of {theme}")
        synastry_items.append({
            "contact_id": contact["id"],
            "title": contact_label,
            "both_ends": hit["both_ends"],
            "slow": hit["slow"],
            "transit_ids": [f"a:{t}" for t in hit["transits_a"]] + [f"b:{t}" for t in hit["transits_b"]],
            "text": paragraph,
        })

    shared_items = []
    for item in activations["shared_points"]:
        ta, tb = by_id[("a", item["transit_a"])], by_id[("b", item["transit_b"])]
        shared_items.append({
            "transit_ids": [f"a:{ta['id']}", f"b:{tb['id']}"],
            "slow": item["slow"],
            "text": text["shared"].format(body=ta["body_name"], point_a=ta["natal_name"], name_a=names["a"],
                                          point_b=tb["natal_name"], name_b=names["b"]),
        })

    in_synastry = set(activations["in_synastry"])
    individual = {}
    for owner, transits in (("a", transits_a), ("b", transits_b)):
        individual[owner] = [{
            "transit_id": f"{owner}:{t['id']}",
            "in_synastry": f"{owner}:{t['id']}" in in_synastry,
            "text": text["individual"].format(name=names[owner]),
        } for t in transits]

    themes = []
    for key, theme in text["themes"].items():
        sources = {"a": [], "b": [], "synastry": []}
        for owner, transits in (("a", transits_a), ("b", transits_b)):
            for t in transits:
                if t["body"] == "moon":
                    continue
                if "aspects" in theme and t["aspect"] not in theme["aspects"]:
                    continue
                if t["body"] in theme.get("bodies", []) or t["natal_id"] in theme.get("points", []):
                    target = "synastry" if f"{owner}:{t['id']}" in in_synastry else owner
                    sources[target].append(f"{owner}:{t['id']}")
        if any(sources.values()):
            where = []
            if sources["synastry"]:
                where.append("a contact between your charts")
            if sources["a"]:
                where.append(f"{possessive(names['a'])} chart")
            if sources["b"]:
                where.append(f"{possessive(names['b'])} chart")
            themes.append({
                "key": key, "label": theme["label"], "text": theme["text"],
                "where": where, "sources": sources,
                "scope": "synastry" if sources["synastry"] else ("both" if sources["a"] and sources["b"] else "one"),
            })
    return {
        "intro": text["intro"],
        "framing": text["framing"],
        "synastry": synastry_items,
        "shared": shared_items,
        "individual": individual,
        "themes": themes,
    }


def transit_items(transits, natal_chart, owner_name=None, owner_key=None):
    return {
        (f"{owner_key}:{t['id']}" if owner_key else t["id"]): transit_reading(t, natal_chart, owner_name, owner_key)
        for t in transits
    }


__all__ = ["transit_reading", "transit_items", "house_lines", "relationship_readings", "transit_content", "the"]
