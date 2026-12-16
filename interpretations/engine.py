"""
engine.py — combines chart data with authored content into readings.

A reading is a plain dictionary:

    {
      "kind": "point" | "sign" | "house" | "aspect" | "pair",
      "id": "mars",
      "title": "Mars in Gemini",
      "subtitle": "10th house · 10° Gem 07'",
      "summary": "one sentence",
      "sections": [{"key": "represents", "label": "...", "paragraphs": ["..."]}],
      "links": ["sign_Gemini", "house_10", "mars__saturn"],
    }

The UI renders every kind of reading with the same component, so new kinds
of explanation can be added here without touching the frontend.
"""

import json
from functools import lru_cache
from pathlib import Path

CONTENT = Path(__file__).resolve().parent / "content"

ELEMENT_OF = {
    "Aries": "Fire", "Leo": "Fire", "Sagittarius": "Fire",
    "Taurus": "Earth", "Virgo": "Earth", "Capricorn": "Earth",
    "Gemini": "Air", "Libra": "Air", "Aquarius": "Air",
    "Cancer": "Water", "Scorpio": "Water", "Pisces": "Water",
}
MODALITY_OF = {
    "Aries": "Cardinal", "Cancer": "Cardinal", "Libra": "Cardinal", "Capricorn": "Cardinal",
    "Taurus": "Fixed", "Leo": "Fixed", "Scorpio": "Fixed", "Aquarius": "Fixed",
    "Gemini": "Mutable", "Virgo": "Mutable", "Sagittarius": "Mutable", "Pisces": "Mutable",
}
RULER_OF = {
    "Aries": "Mars", "Taurus": "Venus", "Gemini": "Mercury", "Cancer": "Moon",
    "Leo": "Sun", "Virgo": "Mercury", "Libra": "Venus", "Scorpio": "Mars",
    "Sagittarius": "Jupiter", "Capricorn": "Saturn", "Aquarius": "Saturn",
    "Pisces": "Jupiter",
}
SIGN_ORDER = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra",
              "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"]
# Points that mirror another point exactly (South Node = North Node + 180°,
# Descendant = Ascendant + 180°, IC = MC + 180°). Their relationships are read
# through their partner, so the pair explorer leaves them out.
MIRROR_POINTS = {"south_node", "descendant", "imum_coeli"}
COMPATIBLE_ELEMENTS = [{"Fire", "Air"}, {"Earth", "Water"}]
# How many signs apart two planets normally are for each aspect.
ASPECT_SIGN_DISTANCE = {"Conjunction": 0, "Sextile": 2, "Square": 3, "Trine": 4, "Opposition": 6}

DIGNITY_SENTENCES = {
    "rulership": "{name} is in [[rulership]] here: this is one of its home signs, so it works naturally and strongly.",
    "exaltation": "{name} is in [[exaltation]] here: tradition considers this a sign where it's at its best.",
    "detriment": "{name} is in [[detriment]] here: opposite its home sign, so it works in a less familiar way that takes more conscious effort.",
    "fall": "{name} is in [[fall]] here: opposite its sign of exaltation, so it can feel less confident and grows through practice.",
}


# --------------------------------------------------------------------------
# Content loading
# --------------------------------------------------------------------------

def _load(name):
    with open(CONTENT / name, encoding="utf-8") as handle:
        return json.load(handle)


@lru_cache(maxsize=1)
def content():
    placements = {}
    for name in ("placements_personal.json", "placements_social.json",
                 "placements_outer.json", "placements_angles.json"):
        placements.update(_load(name))
    return {
        "points": _load("points.json"),
        "signs": _load("signs.json"),
        "houses": _load("houses.json"),
        "aspects": _load("aspects.json"),
        "pairs": _load("pairs.json"),
        "glossary": _load("glossary.json"),
        "element_notes": _load("elements.json"),
        "degrees": _load("degrees.json"),
        "placements": placements,
    }


def glossary():
    return content()["glossary"]


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def ordinal(number):
    if 10 <= number % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"{number}{suffix}"


def pair_key(a, b):
    return "__".join(sorted((a, b)))


def section(key, label, *paragraphs):
    return {"key": key, "label": label, "paragraphs": [p for p in paragraphs if p]}


def lower_first(text):
    return text[:1].lower() + text[1:] if text else text


def list_words(items, conjunction="and"):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + f" {conjunction} " + items[-1]


# Points that take "the" in a sentence: the Sun, the Moon, the North Node...
WITH_ARTICLE = {"Sun", "Moon", "North Node", "South Node", "Ascendant", "Descendant",
                "Midheaven", "Imum Coeli"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def the(name, capital=False):
    """'Moon' -> 'the Moon'; 'Mars' -> 'Mars'."""
    if name not in WITH_ARTICLE:
        return name
    return f"{'The' if capital else 'the'} {name}"


def month_year(value):
    """'1981-02' -> 'February 1981'."""
    year, month = value.split("-")
    return f"{MONTHS[int(month) - 1]} {year}"


def article(word):
    return "an" if word[:1].upper() in "AEIOU" else "a"


def sign_intro(sign, one_liner):
    """'The craftsperson: precise, useful.' -> 'Virgo is the craftsperson of the zodiac: precise, useful.'"""
    head, _, tail = one_liner.partition(":")
    return f"{sign} is {lower_first(head)} of the zodiac:{tail}"


def element_relation(sign_a, sign_b):
    a, b = ELEMENT_OF[sign_a], ELEMENT_OF[sign_b]
    if a == b:
        return f"Both sit in [[{a}]] signs, so they share a temperament and understand each other's style."
    if {a, b} in COMPATIBLE_ELEMENTS:
        return f"[[{a}]] and [[{b}]] are compatible elements, so their styles tend to support each other."
    return f"[[{a}]] and [[{b}]] have quite different temperaments, which adds some translation work between them."


class ChartIndex:
    """Fast lookups into one chart, so readings can cross-reference it."""

    def __init__(self, chart):
        self.chart = chart
        self.points = {p["id"]: p for p in chart["bodies"] + chart["angles"]}
        self.by_name = {p["name"]: p for p in self.points.values()}
        self.houses = {h["number"]: h for h in chart["houses"]}
        self.time_known = chart["input"]["time_known"]
        self.aspects_by_point = {}
        for aspect in chart["aspects"]:
            for end in (aspect["from_id"], aspect["to_id"]):
                self.aspects_by_point.setdefault(end, []).append(aspect)
        self.aspect_by_pair = {pair_key(a["from_id"], a["to_id"]): a for a in chart["aspects"]}

    def house_of(self, point_id):
        return self.points[point_id].get("house")


# --------------------------------------------------------------------------
# Points: planets, nodes, Chiron and angles
# --------------------------------------------------------------------------

def sign_text_for(point_id, sign):
    """The paragraph for this point in this sign, from the most specific content available."""
    library = content()
    specific = library["placements"].get(point_id, {}).get(sign)
    if specific:
        return specific["text"], specific["everyday"]
    sign_entry = library["signs"][sign]
    fallback_field = {"south_node": "comfort_zone", "descendant": "drawn_to", "imum_coeli": "roots"}
    return sign_entry[fallback_field[point_id]], None


def degree_section(point):
    from .degree_readings import degree_section as build
    return build(point)


def point_reading(index, point):
    library = content()
    point_content = library["points"][point["id"]]
    sign = point["sign"]
    sign_content = library["signs"][sign]
    name = point["name"]
    is_angle = point.get("kind") == "angle"
    house_number = point_content.get("natural_house") if is_angle else point.get("house")

    # --- A. what it represents ---------------------------------------------
    represents = [point_content["represents"]]
    if "sign_period" in point:
        start, end = point["sign_period"]["start"], point["sign_period"]["end"]
        represents.append(
            f"{name} was in {sign} from {month_year(start)} to {month_year(end)} (calculated, "
            "including its back-and-forth retrograde crossings), so everyone born in that span "
            "shares this sign. "
            "The personal part of the placement is its house and its aspects."
        )

    # --- B. the sign ---------------------------------------------------------
    sign_paragraph, everyday = sign_text_for(point["id"], sign)
    sign_paragraphs = [sign_paragraph]
    for dignity in point.get("dignities", []):
        if f"[[{dignity}]]" not in sign_paragraph and "in its own sign" not in sign_paragraph \
                and dignity not in sign_paragraph:
            sign_paragraphs.append(DIGNITY_SENTENCES[dignity].format(name=name))
    sign_paragraphs.append(
        f"{sign_intro(sign, sign_content['one_liner'])} "
        f"It's {article(ELEMENT_OF[sign])} [[{ELEMENT_OF[sign]}]], [[{MODALITY_OF[sign]}]] sign. Its strengths are "
        f"{sign_content['strengths']}; its pitfalls are {sign_content['challenges']}."
    )
    if point.get("retrograde") and point_content.get("retrograde"):
        sign_paragraphs.append(point_content["retrograde"])
    if point.get("sign_uncertain"):
        others = [s for s in point["possible_signs"] if s != sign]
        sign_paragraphs.insert(0, (
            f"Your birth time is unknown, and {the(name)} changed sign that day: depending on the "
            f"hour, it was in {list_words(point['possible_signs'], 'or')}. The reading below uses "
            f"{sign} (its position at noon). If you were born at the other end of the day, "
            f"read the {list_words(others)} version too."
        ))
        for other in others:
            other_text, _ = sign_text_for(point["id"], other)
            sign_paragraphs.append(f"If {the(name)} was in {other}: {other_text}")

    # --- C. the house --------------------------------------------------------
    if house_number:
        house_content = library["houses"][str(house_number)]
        area, area_short = house_content["area"], house_content["area_short"]
        if is_angle:
            house_label = f"Where it sits: the {ordinal(house_number)} house"
            house_paragraphs = [point_content["house_line"], house_content["description"]]
        else:
            house_label = f"The house: {ordinal(house_number)} house, {house_content['name'].lower()}"
            house_paragraphs = [
                f"{the(name, capital=True)} sits in your {ordinal(house_number)} house, the area of "
                f"{area}. {point_content['house_line']}",
                house_content["description"],
            ]
    else:
        area = "whichever area of life it falls in (that depends on your birth time)"
        area_short = "your life"
        house_label = "The house: unknown"
        house_paragraphs = [
            f"Houses depend on the exact birth time: the whole frame turns about 1° every four "
            f"minutes. Without a time, we can't say which area of life {the(name)} is focused on. "
            "If you find your birth time later (a birth certificate or hospital record is the "
            "best source), the house will appear here."
        ]

    # --- D. combined -----------------------------------------------------------
    combined = [point_content["combine"].format(style=sign_content["style"], area=area)]
    related = sorted(index.aspects_by_point.get(point["id"], []), key=lambda a: a["orb"])
    if related:
        tightest = related[0]
        other = index.points[tightest["to_id"] if tightest["from_id"] == point["id"] else tightest["from_id"]]
        aspect_content = library["aspects"][tightest["aspect"]]
        combined.append(
            f"Its closest link is a {tightest['aspect'].lower()} to {the(other['name'])} "
            f"([[orb]] {tightest['orb']}°): "
            + lower_first(aspect_content["interaction"].format(
                a=point_content["role"].capitalize(), b=library["points"][other["id"]]["role"]))
        )
        if len(related) > 1:
            names = [the(index.points[a["to_id"] if a["from_id"] == point["id"] else a["from_id"]]["name"])
                     for a in related[1:]]
            combined.append(
                f"It also forms [[aspect]]s with {list_words(names)}. Open each one to see how they interact."
            )
    elif point["id"] == "south_node":
        combined.append(
            "The South Node's aspects are the mirror image of the North Node's, so they're "
            "described there: open the North Node to see them."
        )
    elif point.get("kind") != "angle":
        combined.append(
            f"{the(name, capital=True)} makes no major aspects in your chart. An unaspected planet is often read as a "
            "part of you that runs on its own track, not easily blended with the rest: sometimes "
            "quiet, sometimes all-or-nothing."
        )

    if "degrees" in point:
        from .degree_readings import degree_summary
        combined.append(degree_summary(point))

    # --- E. everyday life and reflection --------------------------------------
    everyday_paragraphs = []
    if everyday:
        everyday_paragraphs.append(everyday)
    if house_number and not is_angle:
        scenes = library["houses"][str(house_number)]["scenes"]
        everyday_paragraphs.append(
            f"Because it's in your {ordinal(house_number)} house, look for it in moments like "
            f"{list_words(scenes, 'or')}."
        )
    everyday_paragraphs.append("A question to sit with: " + point_content["question"].format(area_short=area_short))

    subtitle_parts = [point["formatted"]]
    if house_number and not is_angle:
        subtitle_parts.append(f"{ordinal(house_number)} house")
    if point.get("retrograde") and point.get("kind") == "planet":
        subtitle_parts.append("retrograde")
    if point.get("sign_uncertain"):
        subtitle_parts.append("sign uncertain")

    links = [f"sign_{sign}"]
    if house_number:
        links.append(f"house_{house_number}")
    links += [a["id"] for a in related]

    return {
        "kind": "point",
        "id": point["id"],
        "title": f"{name} in {sign}",
        "subtitle": " · ".join(subtitle_parts),
        "summary": point_content["one_liner"],
        "group": point_content["group"],
        "sections": [
            section("represents", f"What {name} represents", *represents),
            section("sign", f"{name} in {sign}", *sign_paragraphs),
            section("house", house_label, *house_paragraphs),
            *([degree_section(point)] if "degrees" in point else []),
            section("combined", "Putting it together", *combined),
            section("everyday", "In everyday life", *everyday_paragraphs),
        ],
        "links": links,
    }


# --------------------------------------------------------------------------
# Signs
# --------------------------------------------------------------------------

def sign_reading(index, sign):
    library = content()
    sign_content = library["signs"][sign]
    residents = [p for p in index.points.values() if p["sign"] == sign]
    cusps = [h for h in index.chart["houses"] if h["sign"] == sign]
    ruler_name = RULER_OF[sign]
    ruler = index.by_name.get(ruler_name)

    in_chart = []
    if residents:
        in_chart.append(
            f"In your chart, {list_words(the(p['name']) for p in residents)} "
            f"{'is' if len(residents) == 1 else 'are'} in {sign}, so {sign}'s style colours "
            f"{'that part' if len(residents) == 1 else 'those parts'} of you."
        )
    else:
        in_chart.append(
            f"Nothing sits in {sign} in your chart. That's normal: with about a dozen points and "
            "twelve signs, every chart has empty signs. It doesn't mean the qualities are missing."
        )
    if cusps:
        numbers = [ordinal(h["number"]) for h in cusps]
        in_chart.append(
            f"{sign} is on the [[cusp]] of your {list_words(numbers)} house"
            f"{'' if len(cusps) == 1 else 's'}, so you tend to approach "
            + list_words(library["houses"][str(h["number"])]["area_short"] for h in cusps)
            + f" {sign_content['style']}."
        )
    if ruler:
        where = f", in your {ordinal(ruler['house'])} house" if ruler.get("house") else ""
        in_chart.append(
            f"{sign}'s traditional [[ruler]] is {ruler_name}. In your chart {ruler_name} is in "
            f"{ruler['sign']}{where}. Anything in {sign} reports, in a sense, to {ruler_name}."
        )

    return {
        "kind": "sign",
        "id": f"sign_{sign}",
        "title": sign,
        "subtitle": f"{ELEMENT_OF[sign]} · {MODALITY_OF[sign]} · {sign_content['dates']}",
        "summary": sign_content["one_liner"],
        "sections": [
            section("about", f"About {sign}", sign_content["description"]),
            section("style", "Its style",
                    f"Whatever lands in {sign} tends to act {sign_content['style']}.",
                    f"Strengths: {sign_content['strengths']}. Pitfalls: {sign_content['challenges']}."),
            section("in_chart", f"{sign} in your chart", *in_chart),
        ],
        "links": [p["id"] for p in residents] + [h["id"] for h in cusps],
    }


# --------------------------------------------------------------------------
# Houses
# --------------------------------------------------------------------------

def house_reading(index, house):
    library = content()
    number = house["number"]
    house_content = library["houses"][str(number)]
    cusp_sign = house["sign"]
    sign_content = library["signs"][cusp_sign]
    residents = [p for p in index.chart["bodies"] if p.get("house") == number]

    in_chart = [
        f"Your {ordinal(number)} house begins at {house['formatted']}, in {cusp_sign}. "
        f"So you tend to approach {house_content['area_short']} {sign_content['style']}."
    ]
    if residents:
        for resident in residents:
            role = library["points"][resident["id"]]["role"]
            in_chart.append(f"{the(resident['name'], capital=True)} ({resident['formatted']}) brings {role} into this area.")
    else:
        in_chart.append(
            "No planets sit in this house. An empty house isn't an empty part of life: it usually "
            "means this area runs without much drama. Its ruler tells you more."
        )
    ruler_name = RULER_OF[cusp_sign]
    ruler = index.by_name.get(ruler_name)
    if ruler and ruler.get("house"):
        if ruler["house"] == number:
            in_chart.append(
                f"Its [[ruler]], {ruler_name}, sits inside this same house, which strengthens it."
            )
        else:
            other_area = library["houses"][str(ruler["house"])]["area_short"]
            in_chart.append(
                f"Its [[ruler]] (the planet linked to {cusp_sign}) is {ruler_name}, which sits in "
                f"your {ordinal(ruler['house'])} house. That links {house_content['area_short']} "
                f"with {other_area}."
            )

    links = [f"sign_{cusp_sign}"] + [p["id"] for p in residents]
    if ruler:
        links.append(ruler["id"])
    return {
        "kind": "house",
        "id": house["id"],
        "title": f"{ordinal(number)} house: {house_content['name']}",
        "subtitle": f"Begins at {house['formatted']} · {index.chart['input']['house_system']} houses",
        "summary": f"The area of {house_content['area']}.",
        "sections": [
            section("about", "What this house covers", house_content["description"]),
            section("in_chart", "In your chart", *in_chart),
            section("everyday", "In everyday life",
                    f"Think of moments like {list_words(house_content['scenes'], 'or')}."),
        ],
        "links": links,
    }


# --------------------------------------------------------------------------
# Aspects and pairs
# --------------------------------------------------------------------------

def _placement_phrase(index, point):
    house = point.get("house") if point.get("kind") != "angle" else None
    if house:
        area = content()["houses"][str(house)]["area_short"]
        return f"{the(point['name'], capital=True)} is in {point['sign']}, in your {ordinal(house)} house ({area})"
    return f"{the(point['name'], capital=True)} is in {point['sign']}"


def aspect_reading(index, aspect):
    library = content()
    a, b = index.points[aspect["from_id"]], index.points[aspect["to_id"]]
    ca, cb = library["points"][a["id"]], library["points"][b["id"]]
    aspect_content = library["aspects"][aspect["aspect"]]
    roles = {"a": ca["role"], "b": cb["role"]}

    exactness = (
        "very tight, so it's a strong theme" if aspect["orb"] <= 1.5 else
        "fairly close, so it's clearly noticeable" if aspect["orb"] <= 4 else
        "fairly wide, so it's a subtler background theme"
    )
    the_aspect = [
        aspect_content["meaning"],
        f"Here the exact angle would be {aspect['exact_angle']}°; the actual angle is "
        f"{aspect['actual_angle']}°, an [[orb]] of {aspect['orb']}° "
        f"(up to {aspect['allowed_orb']}° is allowed). That's {exactness}.",
    ]
    if aspect.get("phase"):
        the_aspect.append(
            f"It's [[{aspect['phase']}]]: "
            + ("still getting closer to exact as the planets move." if aspect["phase"] == "applying"
               else "already past exact as the planets move.")
        )
    if aspect.get("certainty") == "uncertain":
        the_aspect.append(
            "Because your birth time is unknown, this aspect may not apply: it's within orb at "
            "noon but not across the whole day."
        )

    interaction = [aspect_content["interaction"].format(a=roles["a"].capitalize(), b=roles["b"])]
    note = library["pairs"].get(pair_key(a["id"], b["id"]))
    if note:
        interaction.append(note)

    modifiers = [_placement_phrase(index, a) + "; " + _placement_phrase(index, b) + "."]
    modifiers.append(element_relation(a["sign"], b["sign"]))
    expected = ASPECT_SIGN_DISTANCE.get(aspect["aspect"])
    if expected is not None:
        distance = abs(a["sign_index"] - b["sign_index"]) % 12
        distance = min(distance, 12 - distance)
        if distance != expected:
            modifiers.append(
                f"This is an [[out-of-sign]] {aspect['aspect'].lower()}: the degrees line up, but the "
                "signs don't, so it tends to work more subtly than usual."
            )
    house_a = a.get("house") if a.get("kind") != "angle" else None
    house_b = b.get("house") if b.get("kind") != "angle" else None
    if house_a and house_b and house_a != house_b:
        modifiers.append(
            f"In practice it links two areas of life: "
            f"{library['houses'][str(house_a)]['area_short']} and "
            f"{library['houses'][str(house_b)]['area_short']}."
        )

    return {
        "kind": "aspect",
        "id": aspect["id"],
        "title": f"{a['name']} {aspect['aspect'].lower()} {b['name']}",
        "subtitle": f"{aspect['glyph']} {aspect['exact_angle']}° · orb {aspect['orb']}°"
                    + (f" · {aspect['phase']}" if aspect.get("phase") else ""),
        "summary": f"{the(a['name'], capital=True)} and {the(b['name'])} are {aspect_content['plain']}.",
        "sections": [
            section("aspect", f"What a {aspect['aspect'].lower()} is", *the_aspect),
            section("planets", "The two sides",
                    f"{a['name']}: {ca['one_liner']}", f"{b['name']}: {cb['one_liner']}"),
            section("interaction", "How they interact", *interaction),
            section("modifiers", "Signs and houses", *modifiers),
            section("constructive", "At its best", aspect_content["constructive"].format(**roles)),
            section("challenges", "The challenge", aspect_content["challenges"].format(**roles)),
        ],
        "links": [a["id"], b["id"]],
    }


def pair_reading(index, a, b):
    """For any two points: their aspect if they have one, otherwise an honest 'no aspect'."""
    key = pair_key(a["id"], b["id"])
    aspect = index.aspect_by_pair.get(key)
    if aspect:
        return {"kind": "pair", "id": key, "aspect_id": aspect["id"]}

    library = content()
    separation = index.chart["separations"][key]
    nearest = min(
        ((name, info["angle"]) for name, info in library["aspects"].items() if name in ASPECT_SIGN_DISTANCE),
        key=lambda item: abs(item[1] - separation),
    )
    paragraphs = [
        f"{the(a['name'], capital=True)} and {the(b['name'])} are {separation}° apart. The nearest major aspect is a "
        f"{nearest[0].lower()} ({nearest[1]}°), but they're {abs(nearest[1] - separation):.1f}° away "
        "from it, outside the allowed [[orb]]. So they don't form an aspect in your chart.",
        "That doesn't mean they're unrelated. It means they don't directly push, support or blend "
        "with each other: you may experience them as separate parts of your life.",
    ]
    note = library["pairs"].get(key)
    if note:
        paragraphs.append("What this pair is about in general: " + note)
    return {
        "kind": "pair",
        "id": key,
        "aspect_id": None,
        "title": f"{a['name']} and {b['name']}",
        "subtitle": f"{separation}° apart · no major aspect",
        "summary": "No major aspect between these two.",
        "sections": [
            section("relationship", "Their relationship", *paragraphs),
            section("planets", "The two sides",
                    f"{a['name']}: {library['points'][a['id']]['one_liner']}",
                    f"{b['name']}: {library['points'][b['id']]['one_liner']}"),
        ],
        "links": [a["id"], b["id"]],
    }


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def build_readings(chart):
    """Every reading the UI can open, keyed by id."""
    index = ChartIndex(chart)
    readings = {}

    for point in index.points.values():
        readings[point["id"]] = point_reading(index, point)
    for sign in SIGN_ORDER:
        readings[f"sign_{sign}"] = sign_reading(index, sign)
    for house in chart["houses"]:
        readings[house["id"]] = house_reading(index, house)
    for aspect in chart["aspects"]:
        if aspect["aspect"] in content()["aspects"]:
            readings[aspect["id"]] = aspect_reading(index, aspect)

    point_list = [p for p in index.points.values() if p["id"] not in MIRROR_POINTS]
    pairs = {}
    for i, a in enumerate(point_list):
        for b in point_list[i + 1:]:
            if {a["id"], b["id"]} == {"ascendant", "midheaven"}:
                continue
            pairs[pair_key(a["id"], b["id"])] = pair_reading(index, a, b)

    return {"items": readings, "pairs": pairs, "overview": {"balance": balance_note(chart["balance"])}}


def balance_note(balance):
    """One sentence on the element spread, for the chart overview."""
    elements = balance["elements"]
    ranked = sorted(elements.items(), key=lambda item: -item[1])
    top, count = ranked[0]
    text = "Counted across the ten planets. "
    if count >= 4:
        text += f"[[{top}]] is emphasised: {lower_first(content()['element_notes'][top])}"
    else:
        text += "Your planets are spread fairly evenly across the elements."
    missing = [name for name, n in elements.items() if n == 0]
    if missing:
        text += (f" There are no planets in {list_words((f'[[{m}]]' for m in missing), 'or')}: "
                 "those qualities may be something you develop consciously, or look for in other people.")
    return text
