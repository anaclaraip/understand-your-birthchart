"""
synastry_readings.py — words for a synastry, built from calculated data.

Inputs: the two natal charts (each with its own readings and degree
profiles), the synastry calculation from synastry.py, the two names, and
the relationship type. The relationship type only selects content (lenses,
tone frames, category emphasis); it never touches a number. Every sentence
refers to a contact, overlay or degree that is present in the calculation.
"""

from functools import lru_cache

from .engine import _load, content, element_relation, ordinal, pair_key, section

RELATIONSHIP_TYPES = ("romantic", "friendship", "family", "professional", "general")
DEFAULT_TYPE = "general"
# "Alex's Sun conjunct Sam's Moon", not "conjunction": how astrologers say it.
ASPECT_VERB = {"Conjunction": "conjunct", "Opposition": "opposite"}


def verb(aspect_name):
    return ASPECT_VERB.get(aspect_name, aspect_name.lower())


TONE_VERB = {"harmony": "with ease", "tension": "with friction", "blend": "by merging",
             "polarity": "from opposite sides"}


@lru_cache(maxsize=1)
def synastry_content():
    return {"synastry": _load("synastry.json"), "types": _load("relationship_types.json")}


def relationship_types():
    """The list the UI offers, from content (so labels live in one place)."""
    types = synastry_content()["types"]
    return [{"key": key, "label": types[key]["label"], "intro": types[key]["intro"]} for key in RELATIONSHIP_TYPES]


def possessive(name):
    return f"{name}'" if name.endswith("s") and not name.endswith("ss") else f"{name}'s"


class Pair:
    """The two people, their charts and names, and the chosen relationship type."""

    def __init__(self, chart_a, chart_b, names, rtype):
        self.charts = {"a": chart_a, "b": chart_b}
        self.names = {"a": names[0], "b": names[1]}
        self.points = {owner: {p["id"]: p for p in chart["bodies"] + chart["angles"]}
                       for owner, chart in self.charts.items()}
        self.rtype = rtype
        self.type_content = synastry_content()["types"][rtype]
        self.text = synastry_content()["synastry"]

    def label(self, owner, point_id):
        """'Alex's Venus'."""
        return f"{possessive(self.names[owner])} {self.points[owner][point_id]['name']}"

    def lens(self, point_id):
        return self.type_content["lens"][point_id]

    def house_phrase(self, owner, point):
        if point.get("kind") == "angle" or not point.get("house"):
            return ""
        return f", in {possessive(self.names[owner])} own {ordinal(point['house'])} house"


def _strength(text, orb):
    return text["strong"] if orb <= 2 else text["moderate"] if orb <= 4 else text["wide"]


# --------------------------------------------------------------------------
# One inter-chart aspect
# --------------------------------------------------------------------------

def aspect_reading(pair, aspect, synastry):
    text = pair.text
    a = pair.points["a"][aspect["a_id"]]
    b = pair.points["b"][aspect["b_id"]]
    la, lb = pair.label("a", a["id"]), pair.label("b", b["id"])
    tone = text["tone_of"][aspect["aspect"]]
    aspect_text = text["aspects"][aspect["aspect"]]
    degree_text = text["degree"]
    type_label = pair.type_content["label"].lower()

    contact = [
        f"{la} is at {a['formatted_precise']}{pair.house_phrase('a', a)}. "
        f"{lb} is at {b['formatted_precise']}{pair.house_phrase('b', b)}.",
        f"Together they form {'an' if aspect['aspect'][0] in 'AEIOU' else 'a'} {aspect['aspect'].lower()}: "
        f"the exact angle would be {aspect['exact_angle']}°, the actual separation is "
        f"{aspect['actual_angle']}°, so the [[orb]] is {aspect['orb_formatted']} ({aspect['orb']}°).",
    ]
    if aspect["orb_exact"] <= 1 / 6:
        contact.append(degree_text["exact"].format(orb=aspect["orb_formatted"]))
    elif aspect["near_exact"]:
        contact.append(degree_text["near_exact"].format(orb=aspect["orb_formatted"]))
    else:
        contact.append(degree_text["normal"].format(
            orb=aspect["orb_formatted"], allowed=aspect["allowed_orb"],
            strength=_strength(degree_text, aspect["orb_exact"])))
    if aspect["generational"]:
        contact.append(text["generational"])
    if aspect["certainty"] == "uncertain":
        contact.append(text["uncertain"])

    sides = [
        f"{la} ({a['formatted']}): {pair.lens(a['id'])}.",
        f"{lb} ({b['formatted']}): {pair.lens(b['id'])}.",
    ]

    how = [aspect_text["meaning"]]
    note = text["pairs"].get(pair_key(a["id"], b["id"]))
    if note:
        how.append(note)
    if a.get("kind") != "angle" and b.get("kind") != "angle":
        how.append(element_relation(a["sign"], b["sign"]).replace("Both sit", "Both planets sit"))

    in_context = [
        pair.type_content["tone"][tone],
        f"Here, {la} ({pair.lens(a['id'])}) meets {lb} ({pair.lens(b['id'])}) {TONE_VERB[tone]}.",
    ]

    roles = {"a": la, "b": lb}
    degree_paragraphs = []
    connections = synastry["degree_connections"]
    for shared in connections["shared_degree"]:
        if shared["aspect_id"] == aspect["id"]:
            degree_paragraphs.append(degree_text["shared_with_aspect"].format(
                degree=shared["degree"], a_position=shared["a_position"], b_position=shared["b_position"],
                aspect=aspect["aspect"].lower()))
    for item in connections["emphasised_degree"]:
        if item["aspect_id"] == aspect["id"]:
            kinds = " and ".join(degree_text["kinds"][k] for k in item["kinds"])
            degree_paragraphs.append(degree_text["emphasised"].format(
                owner=pair.names[item["owner"]], point=pair.points[item["owner"]][item["point_id"]]["name"],
                kinds=kinds, position=item["position"]))
    for owner, point in (("a", a), ("b", b)):
        profile = point.get("degrees")
        if profile:
            degree_paragraphs.append(
                f"{pair.label(owner, point['id'])} at {point['degree']}° carries a "
                f"{profile['degree_theory']['sign']} undertone in [[Degree theory]] "
                f"(Sabian degree {profile['sabian']['label']}).")

    sections = [
        section("contact", "The contact", *contact),
        section("sides", "What each placement represents", *sides),
        section("how", f"How a {aspect['aspect'].lower()} works between two people", *how),
        section("context", f"In a {type_label}", *in_context),
        section("constructive", "Constructive expressions", aspect_text["constructive"].format(**roles)),
        section("challenges", "Potential challenges", aspect_text["challenges"].format(**roles)),
        section("degrees", "Degree detail", *degree_paragraphs),
    ]
    return {
        "kind": "synastry_aspect",
        "id": aspect["id"],
        "title": f"{la} {verb(aspect['aspect'])} {lb}",
        "subtitle": f"{aspect['glyph']} {aspect['exact_angle']}° · orb {aspect['orb_formatted']}"
                    f" · {a['formatted']} / {b['formatted']}",
        "summary": f"{la} and {lb} meet {TONE_VERB[tone]}.",
        "tone": tone,
        "sections": [s for s in sections if s["paragraphs"]],
        "links": [f"a.{a['id']}", f"b.{b['id']}"],
    }


# --------------------------------------------------------------------------
# House overlays
# --------------------------------------------------------------------------

def overlay_reading(pair, item, giver, receiver):
    text = pair.text["overlays"]
    house_content = content()["houses"][str(item["house"])]
    point_name = item["name"]
    paragraphs = [
        text["houses"][str(item["house"])].format(
            giver=pair.names[giver], receiver=pair.names[receiver], point=point_name),
        f"{possessive(pair.names[giver])} {point_name} stands for {pair.lens(item['point_id'])}; "
        f"{possessive(pair.names[receiver])} {ordinal(item['house'])} house covers {house_content['area']}.",
    ]
    if item["uncertain"]:
        paragraphs.append(pair.text["uncertain"])
    return {
        "kind": "overlay",
        "id": item["id"],
        "title": f"{possessive(pair.names[giver])} {point_name} in {possessive(pair.names[receiver])} "
                 f"{ordinal(item['house'])} house",
        "subtitle": f"{item['position']} · {house_content['name']}",
        "summary": pair.type_content["overlay"].format(giver=pair.names[giver], receiver=pair.names[receiver]),
        "sections": [
            section("meaning", "What it means", *paragraphs),
            section("method", "How this is worked out", text["explain"].format(
                giver=pair.names[giver], receiver=pair.names[receiver])),
        ],
        "links": [item["owned_id"]],
    }


# --------------------------------------------------------------------------
# One person's placement, seen inside the synastry
# --------------------------------------------------------------------------

def placement_reading(pair, owner, point_id, synastry, aspect_readings):
    chart = pair.charts[owner]
    natal = chart["readings"]["items"][point_id]
    other = "b" if owner == "a" else "a"
    contacts = [a for a in synastry["aspects"] if a[f"{owner}_id"] == point_id]
    lines = []
    for aspect in contacts:
        partner_id = aspect[f"{other}_id"]
        lines.append(f"{aspect['aspect']} {pair.label(other, partner_id)} "
                     f"({aspect['orb_formatted']}): {aspect_readings[aspect['id']]['summary']}")
    if not lines:
        lines.append(f"{pair.label(owner, point_id)} makes no contacts with "
                     f"{possessive(pair.names[other])} chart within the synastry orbs.")
    overlay_key = f"{owner}_in_{other}"
    overlay = next((o for o in synastry["overlays"][overlay_key]["items"] if o["point_id"] == point_id), None)
    if overlay:
        lines.append(f"It falls in {possessive(pair.names[other])} {ordinal(overlay['house'])} house.")

    reading = dict(natal)
    reading["id"] = f"{owner}.{point_id}"
    reading["owner"] = owner
    reading["title"] = f"{possessive(pair.names[owner])} {natal['title']}"
    # The natal text says "your": in synastry it belongs to a named person.
    reading["sections"] = [
        section("synastry", f"With {pair.names[other]}", *lines),
        section("lens", f"In a {pair.type_content['label'].lower()}",
                f"{pair.label(owner, point_id)} stands for {pair.lens(point_id)}."),
        *[dict(s, label=f"In {possessive(pair.names[owner])} own chart: {s['label']}") for s in natal["sections"]],
    ]
    reading["links"] = [a["id"] for a in contacts] + ([overlay["id"]] if overlay else [])
    return reading


# --------------------------------------------------------------------------
# Overview by category
# --------------------------------------------------------------------------

def _matches(category, aspect, tone):
    if "tones" in category and tone not in category["tones"]:
        return False
    if "pairs" in category:
        return pair_key(aspect["a_id"], aspect["b_id"]) in category["pairs"]
    return aspect["a_id"] in category["points"] or aspect["b_id"] in category["points"]


def overview(pair, synastry):
    text = pair.text
    types = pair.type_content
    labels = text["category_labels_by_type"].get(pair.rtype, {})
    meaningful = [a for a in synastry["aspects"] if not a["generational"]]
    categories = []
    for key in types["categories"]:
        category = text["categories"][key]
        matched = [a for a in meaningful if _matches(category, a, text["tone_of"][a["aspect"]])]
        counts = {"harmony": 0, "tension": 0, "blend": 0}
        for a in matched:
            tone = text["tone_of"][a["aspect"]]
            counts["tension" if tone == "polarity" else tone] += 1
        paragraphs = [category["explain"]]
        if not matched:
            paragraphs.append(text["overview"]["none"])
        else:
            paragraphs.append(text["overview"]["count"].format(
                count=len(matched), plural="" if len(matched) == 1 else "s", **counts))
            if key not in ("challenges", "understanding"):
                if counts["harmony"] + counts["blend"] >= 2 * max(counts["tension"], 1) and counts["tension"] <= 1:
                    paragraphs.append(text["overview"]["mostly_harmony"])
                elif counts["tension"] >= 2 * max(counts["harmony"] + counts["blend"], 1):
                    paragraphs.append(text["overview"]["mostly_tension"])
                else:
                    paragraphs.append(text["overview"]["mixed"])
            for a in matched[:4]:
                tone = text["tone_of"][a["aspect"]]
                note = text["pairs"].get(pair_key(a["a_id"], a["b_id"]))
                gist = note.split(". ")[0].rstrip(".") + "." if note else (
                    f"{pair.label('a', a['a_id'])} brings {pair.lens(a['a_id'])}.")
                paragraphs.append(
                    f"{pair.label('a', a['a_id'])} {verb(a['aspect'])} {pair.label('b', a['b_id'])} "
                    f"(orb {a['orb_formatted']}, meeting {TONE_VERB[tone]}). {gist}"
                    + (" May not apply: a birth time is unknown." if a["certainty"] == "uncertain" else ""))
        emphasised = key in types["emphasis"]
        if emphasised:
            paragraphs.append(text["overview"]["emphasis"].format(type=types["noun"]))
        categories.append({
            "key": key,
            "label": labels.get(key, category["label"]),
            "emphasised": emphasised,
            "paragraphs": paragraphs,
            "aspect_ids": [a["id"] for a in matched],
        })

    limitations = []
    for item in synastry["limitations"]:
        limitations.append(text["limitations"][item["message_key"]].format(name=pair.names[item["owner"]]))
    return {
        "intro": text["intro"],
        "type_intro": types["intro"],
        "framing": text["framing"],
        "categories": categories,
        "limitations": limitations,
        "generational_count": len(synastry["aspects"]) - len(meaningful),
    }


def degree_overview(pair, synastry):
    text = pair.text["degree"]
    connections = synastry["degree_connections"]
    aspects = {a["id"]: a for a in synastry["aspects"]}
    near = []
    for item in connections["near_exact"]:
        a = aspects[item["aspect_id"]]
        near.append({
            "aspect_id": a["id"],
            "text": f"{pair.label('a', a['a_id'])} ({a['a_position']}) {verb(a['aspect'])} "
                    f"{pair.label('b', a['b_id'])} ({a['b_position']}), orb {item['orb_formatted']}"
                    + (" (exact)" if item["exact"] else ""),
        })
    shared = []
    for item in connections["shared_degree"]:
        if item["aspect_id"]:
            body = text["shared_with_aspect"].format(
                degree=item["degree"], a_position=item["a_position"], b_position=item["b_position"],
                aspect=item["aspect"].lower())
        else:
            body = text["shared_without_aspect"].format(
                degree=item["degree"], a_position=item["a_position"], b_position=item["b_position"],
                distance=item["sign_distance"], plural="" if item["sign_distance"] == 1 else "s",
                theory_sign=item["degree_theory_sign"])
        shared.append({
            "aspect_id": item["aspect_id"],
            "is_aspect": bool(item["aspect_id"]),
            "title": f"{pair.label('a', item['a_id'])} and {pair.label('b', item['b_id'])} at {item['degree']}°",
            "text": body,
        })
    emphasised = []
    for item in connections["emphasised_degree"]:
        kinds = " and ".join(text["kinds"][k] for k in item["kinds"])
        emphasised.append({
            "aspect_id": item["aspect_id"],
            "text": text["emphasised"].format(
                owner=pair.names[item["owner"]], point=pair.points[item["owner"]][item["point_id"]]["name"],
                kinds=kinds, position=item["position"]),
        })
    return {"near_exact": near, "shared_degree": shared, "emphasised_degree": emphasised}


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def build_synastry_readings(chart_a, chart_b, synastry, names, rtype=DEFAULT_TYPE):
    if rtype not in RELATIONSHIP_TYPES:
        raise ValueError(f"Unknown relationship type: {rtype}")
    pair = Pair(chart_a, chart_b, names, rtype)
    items = {}
    for aspect in synastry["aspects"]:
        items[aspect["id"]] = aspect_reading(pair, aspect, synastry)
    for key, giver, receiver in (("a_in_b", "a", "b"), ("b_in_a", "b", "a")):
        for item in synastry["overlays"][key]["items"]:
            items[item["id"]] = overlay_reading(pair, item, giver, receiver)
    aspect_readings = dict(items)
    for owner in ("a", "b"):
        for point_id in pair.points[owner]:
            if point_id in pair.charts[owner]["readings"]["items"]:
                items[f"{owner}.{point_id}"] = placement_reading(pair, owner, point_id, synastry, aspect_readings)

    unavailable = {}
    for key, giver, receiver in (("a_in_b", "a", "b"), ("b_in_a", "b", "a")):
        if not synastry["overlays"][key]["available"]:
            unavailable[key] = pair.text["overlays"]["unavailable"].format(
                giver=pair.names[giver], receiver=pair.names[receiver])

    return {
        "relationship_type": rtype,
        "relationship_label": pair.type_content["label"],
        "items": items,
        "overview": overview(pair, synastry),
        "degrees": degree_overview(pair, synastry),
        "overlays_unavailable": unavailable,
        "overlay_explain": pair.text["overlays"]["explain"].format(
            giver=pair.names["a"], receiver=pair.names["b"]),
    }
