"""
chart.py — the calculation core of the project.

This file knows nothing about the web, and nothing about interpretation. It
takes birth data in and returns a plain Python dictionary out. That separation
matters: you can test this file from the terminal, and every placement the site
ever shows comes from here and nowhere else.

The astronomy is done by the Swiss Ephemeris (`pyswisseph`). The planets use
its built-in "Moshier" mode, which needs no data files and is accurate to about
one arcsecond between 1800 and 2100. Chiron is an asteroid, which Moshier mode
does not cover, so it is read from the small data file in `ephe/`.
"""

import copy
import threading
from datetime import datetime, timedelta, timezone as dt_timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import swisseph as swe

EPHE_PATH = Path(__file__).resolve().parent / "ephe"


_thread_state = threading.local()


def use_ephemeris_files():
    """
    Point the Swiss Ephemeris at our data files. The library keeps this
    setting per thread, and a web server answers each request on its own
    thread, so it is done once per thread: here, and again right before any
    body that needs a data file (cached charts skip the full calculation, so
    the setting can't rely on having been made by an earlier step).
    """
    if getattr(_thread_state, "ephemeris_ready", False):
        return
    swe.set_ephe_path(str(EPHE_PATH))
    _thread_state.ephemeris_ready = True


use_ephemeris_files()

# --------------------------------------------------------------------------
# Reference data
# --------------------------------------------------------------------------

# The zodiac is a 360° circle divided into 12 equal 30° slices. Everything in
# this file is ultimately a position on that circle, measured in degrees from
# 0° Aries. So a planet at 83.95° is 83.95 - (2 * 30) = 23.95° into Gemini.
SIGNS = [
    "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
    "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
]

SIGN_GLYPHS = ["♈", "♉", "♊", "♋", "♌", "♍", "♎", "♏", "♐", "♑", "♒", "♓"]

ELEMENTS = {
    "Fire": ["Aries", "Leo", "Sagittarius"],
    "Earth": ["Taurus", "Virgo", "Capricorn"],
    "Air": ["Gemini", "Libra", "Aquarius"],
    "Water": ["Cancer", "Scorpio", "Pisces"],
}

MODALITIES = {
    "Cardinal": ["Aries", "Cancer", "Libra", "Capricorn"],
    "Fixed": ["Taurus", "Leo", "Scorpio", "Aquarius"],
    "Mutable": ["Gemini", "Virgo", "Sagittarius", "Pisces"],
}

# The bodies we calculate, in traditional order: (id, name, ephemeris id, glyph).
# swe.SUN, swe.MOON etc. are just integer IDs the ephemeris library uses.
BODIES = [
    ("sun", "Sun", swe.SUN, "☉"),
    ("moon", "Moon", swe.MOON, "☽"),
    ("mercury", "Mercury", swe.MERCURY, "☿"),
    ("venus", "Venus", swe.VENUS, "♀"),
    ("mars", "Mars", swe.MARS, "♂"),
    ("jupiter", "Jupiter", swe.JUPITER, "♃"),
    ("saturn", "Saturn", swe.SATURN, "♄"),
    ("uranus", "Uranus", swe.URANUS, "♅"),
    ("neptune", "Neptune", swe.NEPTUNE, "♆"),
    ("pluto", "Pluto", swe.PLUTO, "♇"),
    ("chiron", "Chiron", swe.CHIRON, "⚷"),
    ("north_node", "North Node", swe.TRUE_NODE, "☊"),
]

# Bodies read from data files rather than Moshier's built-in theory.
FILE_BODIES = {"chiron"}

ANGLE_IDS = {
    "Ascendant": "ascendant", "Midheaven": "midheaven",
    "Descendant": "descendant", "Imum Coeli": "imum_coeli",
}
ANGLE_GLYPHS = {"Ascendant": "AC", "Midheaven": "MC", "Descendant": "DC", "Imum Coeli": "IC"}

# Traditional (pre-telescope) rulerships. Note there are only seven rulers for
# twelve signs, so five planets rule two signs each.
RULERSHIPS = {
    "Aries": "Mars", "Taurus": "Venus", "Gemini": "Mercury", "Cancer": "Moon",
    "Leo": "Sun", "Virgo": "Mercury", "Libra": "Venus", "Scorpio": "Mars",
    "Sagittarius": "Jupiter", "Capricorn": "Saturn", "Aquarius": "Saturn",
    "Pisces": "Jupiter",
}

EXALTATIONS = {
    "Aries": "Sun", "Taurus": "Moon", "Cancer": "Jupiter", "Virgo": "Mercury",
    "Libra": "Saturn", "Capricorn": "Mars", "Pisces": "Venus",
}

# An "aspect" is a meaningful angle between two bodies. The orb is how far off
# exact the angle is allowed to be and still count.
ASPECTS = [
    ("Conjunction", 0, 8, "☌", "major"),
    ("Opposition", 180, 8, "☍", "major"),
    ("Trine", 120, 7, "△", "major"),
    ("Square", 90, 7, "□", "major"),
    ("Sextile", 60, 5, "⚹", "major"),
    ("Quincunx", 150, 3, "⚻", "minor"),
    ("Semisextile", 30, 2, "⚺", "minor"),
    ("Sesquiquadrate", 135, 2, "⚼", "minor"),
    ("Semisquare", 45, 2, "∠", "minor"),
]

HOUSE_SYSTEMS = {
    "placidus": (b"P", "Placidus"),
    "whole_sign": (b"W", "Whole Sign"),
    "koch": (b"K", "Koch"),
    "equal": (b"A", "Equal"),
    "porphyry": (b"O", "Porphyry"),
    "regiomontanus": (b"R", "Regiomontanus"),
}

# Used when the requested system cannot be drawn at the birth latitude.
FALLBACK_HOUSE_SYSTEM = "porphyry"


class ChartInputError(ValueError):
    """Bad input the user can fix: an unknown time zone, an impossible date."""


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def normalise(degrees):
    """Wrap any angle into the 0–360 range. -10 becomes 350, 370 becomes 10."""
    return degrees % 360


def dms(degrees):
    """
    Split a non-negative angle into whole degrees, minutes and seconds.

    Truncated, never rounded: astrologers read 17°59'50" as being in the
    17th degree, and rounding up could even push 29°59'59.8" into the next
    sign. Truncating keeps every displayed figure inside the true position.
    """
    total_seconds = int(degrees * 3600 + 1e-7)  # the epsilon absorbs float noise like 16.999999999
    whole, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return whole, minutes, seconds


def format_dms(degrees, seconds=False):
    """5.5 -> "5°30'"; with seconds -> "5°30'00\""."""
    whole, minutes, secs = dms(abs(degrees))
    text = f"{whole}°{minutes:02d}'"
    return text + f'{secs:02d}"' if seconds else text


def split_position(longitude):
    """
    Turn an absolute zodiac longitude (0–360) into the parts astrologers use.

    137.5356 -> Leo, 17 degrees, 32 minutes, 8 seconds.

    The longitude itself is passed through untouched elsewhere; these fields
    are for display and for techniques that work by whole degrees.
    """
    longitude = normalise(longitude)
    sign_index = int(longitude // 30)          # which 30° slice we are in
    degrees_in_sign = longitude - sign_index * 30
    whole_degrees, minutes, seconds = dms(degrees_in_sign)
    sign = SIGNS[sign_index]

    return {
        "sign": sign,
        "sign_glyph": SIGN_GLYPHS[sign_index],
        "sign_index": sign_index,
        "degree": whole_degrees,
        "minute": minutes,
        "second": seconds,
        # Unrounded position within the sign, 0 ≤ x < 30.
        "degree_in_sign": degrees_in_sign,
        "formatted": f"{whole_degrees}°{minutes:02d}' {sign}",
        "formatted_precise": f"{whole_degrees}°{minutes:02d}'{seconds:02d}\" {sign}",
    }


def angular_distance(a, b):
    """
    The shortest way round the circle between two longitudes, 0–180.

    Going from 350° to 10° is 20°, not 340°, so we take the shorter arc.
    """
    difference = abs(normalise(a) - normalise(b))
    return difference if difference <= 180 else 360 - difference


def classify(sign, table):
    """Look up which group (element or modality) a sign belongs to."""
    for group, members in table.items():
        if sign in members:
            return group
    return None


# --------------------------------------------------------------------------
# Step 1 — turn a birth moment into a Julian Day number
# --------------------------------------------------------------------------

def resolve_local_time(date_string, time_string, timezone_name, fold=0):
    """
    Build the birth moment in its own time zone, and say whether the clock
    time was normal, skipped or repeated.

    Twice a year, daylight saving breaks the clock:
      - "nonexistent": in spring the clock jumps (02:00 -> 03:00), so 02:30
        never happened. Someone may still have written it down.
      - "ambiguous": in autumn the clock falls back, so 02:30 happened twice.
        `fold=0` picks the first (daylight) one, `fold=1` the second.

    Both are rare and both used to be answered silently. Now they are reported.
    """
    try:
        zone = ZoneInfo(timezone_name)
    except Exception as error:
        raise ChartInputError(f"Unknown time zone: {timezone_name}") from error

    try:
        year, month, day = (int(part) for part in date_string.split("-"))
        hour, minute = (int(part) for part in time_string.split(":")[:2])
        local = datetime(year, month, day, hour, minute, tzinfo=zone, fold=fold)
    except (ValueError, TypeError) as error:
        raise ChartInputError(f"Not a valid date and time: {date_string} {time_string}") from error

    first = local.replace(fold=0)
    second = local.replace(fold=1)
    if first.utcoffset() == second.utcoffset():
        status = "ok"
    else:
        # A wall time that does not survive a round trip through UTC did not exist.
        round_trip = first.astimezone(ZoneInfo("UTC")).astimezone(zone)
        if round_trip.replace(tzinfo=None) != first.replace(tzinfo=None):
            status = "nonexistent"
        else:
            status = "ambiguous"

    return local, status


def to_julian_day(local_moment):
    """
    Astronomy does not use calendars and time zones. It uses the Julian Day:
    one continuous count of days since 4713 BC. Every calculation below needs
    this number, so this conversion is the real first step of any chart.

    ZoneInfo handles daylight saving, including historical rule changes,
    which is why we never add a fixed offset by hand.
    """
    utc_moment = local_moment.astimezone(ZoneInfo("UTC"))
    decimal_hours = utc_moment.hour + utc_moment.minute / 60 + utc_moment.second / 3600
    julian_day = swe.julday(
        utc_moment.year, utc_moment.month, utc_moment.day, decimal_hours
    )
    return julian_day, utc_moment


def describe_offset(local_moment):
    """'UTC−3', 'UTC+5:30' — the offset that was actually in force that day."""
    offset = local_moment.utcoffset()
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "−"
    hours, minutes = divmod(abs(total_minutes), 60)
    text = f"UTC{sign}{hours}" + (f":{minutes:02d}" if minutes else "")
    return {
        "utc_offset": text,
        "utc_offset_minutes": total_minutes,
        "daylight_saving": bool(local_moment.dst()),
        "abbreviation": local_moment.tzname(),
    }


# --------------------------------------------------------------------------
# Step 2 — where the planets were
# --------------------------------------------------------------------------

def body_longitude(julian_day, body_key, body_id):
    """Longitude and daily speed of one body. Raises swe.Error if unavailable."""
    if body_key in FILE_BODIES:
        use_ephemeris_files()
        flags = swe.FLG_SWIEPH | swe.FLG_SPEED
    else:
        # FLG_MOSEPH picks the built-in ephemeris (no data files needed).
        flags = swe.FLG_MOSEPH | swe.FLG_SPEED
    # calc_ut returns six values: longitude, latitude, distance, and the
    # speed of each of those. We only need the first and the fourth.
    values, _status = swe.calc_ut(julian_day, body_id, flags)
    return values[0], values[3]


def calculate_bodies(julian_day, notes=None):
    """Ask the ephemeris for each body's zodiac longitude at that moment."""
    bodies = []
    for key, name, body_id, glyph in BODIES:
        try:
            longitude, daily_speed = body_longitude(julian_day, key, body_id)
        except swe.Error:
            # Chiron's data file covers 1800–2399. Outside that we say so
            # instead of failing the whole chart.
            if notes is not None:
                notes.append({
                    "code": "body_unavailable",
                    "message": f"{name} could not be calculated for this date.",
                })
            continue

        position = split_position(longitude)
        bodies.append({
            "id": key,
            "name": name,
            "kind": "node" if "node" in key else "planet",
            "glyph": glyph,
            # Full precision: never rounded inside the engine.
            "longitude": normalise(longitude),
            "speed": daily_speed,
            # Negative speed means the planet appears to move backwards
            # against the stars from where we stand. That is retrograde.
            "retrograde": daily_speed < 0,
            "element": classify(position["sign"], ELEMENTS),
            "modality": classify(position["sign"], MODALITIES),
            "dignities": find_dignities(name, position["sign"]),
            **position,
        })

    # The South Node is not calculated separately — it is always exactly
    # opposite the North Node, so we derive it. Cheaper and always consistent.
    north = next(b for b in bodies if b["id"] == "north_node")
    south_longitude = normalise(north["longitude"] + 180)
    south_position = split_position(south_longitude)
    bodies.append({
        "id": "south_node",
        "name": "South Node",
        "kind": "node",
        "glyph": "☋",
        "longitude": south_longitude,
        "speed": north["speed"],
        "retrograde": north["retrograde"],
        "element": classify(south_position["sign"], ELEMENTS),
        "modality": classify(south_position["sign"], MODALITIES),
        "dignities": [],
        **south_position,
    })

    return bodies


GENERATIONAL_BODIES = {"uranus": swe.URANUS, "neptune": swe.NEPTUNE, "pluto": swe.PLUTO}


def sign_period(julian_day, body_key):
    """
    When did a slow planet enter its current sign, and when did it finally
    leave? This is what makes an outer-planet placement 'generational', so we
    calculate it rather than printing dates from memory.

    Retrograde motion makes planets cross a sign boundary up to three times,
    so 'entered' means the first entry of that stay and 'left' the last exit:
    we keep walking until the planet has been out of the sign for over a year.
    """
    body_id = GENERATIONAL_BODIES[body_key]
    sign = int(body_longitude(julian_day, body_key, body_id)[0] // 30)
    step, settle = 5.0, 400.0

    def walk(direction):
        last_inside, cursor = julian_day, julian_day
        while abs(cursor - last_inside) < settle:
            cursor += direction * step
            if int(body_longitude(cursor, body_key, body_id)[0] // 30) == sign:
                last_inside = cursor
        return last_inside

    def month(jd):
        year, month_number, _day, _hour = swe.revjul(jd)
        return f"{year}-{month_number:02d}"

    return {"start": month(walk(-1)), "end": month(walk(+1))}


def find_dignities(planet, sign):
    """
    Essential dignity: how comfortable a planet is in the sign it lands in.

    Rather than hard-coding four tables, we derive two of them. Detriment is
    always the sign opposite the one a planet rules; fall is always opposite
    its exaltation. Less data to keep correct, and it shows the symmetry.
    """
    if planet not in RULERSHIPS.values() and planet not in EXALTATIONS.values():
        return []  # outer planets, Chiron and the Nodes have no traditional dignity

    sign_index = SIGNS.index(sign)
    opposite_sign = SIGNS[(sign_index + 6) % 12]

    found = []
    if RULERSHIPS[sign] == planet:
        found.append("rulership")
    if EXALTATIONS.get(sign) == planet:
        found.append("exaltation")
    if RULERSHIPS[opposite_sign] == planet:
        found.append("detriment")
    if EXALTATIONS.get(opposite_sign) == planet:
        found.append("fall")

    return found


# --------------------------------------------------------------------------
# Step 3 — the houses
# --------------------------------------------------------------------------

def calculate_houses(julian_day, latitude, longitude, system_key, notes=None):
    """
    Houses divide the sky by where the Earth was turned at that moment, so
    unlike planets they depend on birth *place* and are very sensitive to
    birth *time* — the whole frame rotates about 1° every four minutes.

    Placidus and Koch cannot be constructed inside the polar circles: some
    degrees of the zodiac never rise there. If the ephemeris refuses, we fall
    back to Porphyry, which always works, and record why.
    """
    system_code, system_name = HOUSE_SYSTEMS[system_key]
    try:
        cusps, ascmc = swe.houses(julian_day, latitude, longitude, system_code)
    except swe.Error:
        fallback_code, fallback_name = HOUSE_SYSTEMS[FALLBACK_HOUSE_SYSTEM]
        cusps, ascmc = swe.houses(julian_day, latitude, longitude, fallback_code)
        if notes is not None:
            notes.append({
                "code": "house_system_fallback",
                "message": (
                    f"{system_name} houses cannot be calculated at latitude "
                    f"{latitude:.1f}°, inside the polar circle. "
                    f"{fallback_name} houses are used instead."
                ),
            })
        system_key, system_name = FALLBACK_HOUSE_SYSTEM, fallback_name

    houses = []
    for number, cusp_longitude in enumerate(cusps, start=1):
        houses.append({
            "id": f"house_{number}",
            "number": number,
            "longitude": normalise(cusp_longitude),
            **split_position(cusp_longitude),
        })

    # ascmc holds the chart angles. The first two are the ones that matter most.
    angles = {
        "Ascendant": ascmc[0],
        "Midheaven": ascmc[1],
        "Descendant": normalise(ascmc[0] + 180),
        "Imum Coeli": normalise(ascmc[1] + 180),
    }
    formatted_angles = [
        {
            "id": ANGLE_IDS[name],
            "name": name,
            "kind": "angle",
            "glyph": ANGLE_GLYPHS[name],
            "longitude": normalise(value),
            "element": classify(split_position(value)["sign"], ELEMENTS),
            "modality": classify(split_position(value)["sign"], MODALITIES),
            **split_position(value),
        }
        for name, value in angles.items()
    ]

    return houses, formatted_angles, system_key, system_name


def assign_house(body_longitude, houses):
    """
    Work out which house a planet falls in.

    Houses are unequal in most systems, so we cannot divide by 30. We walk
    round the wheel and find the house whose cusp the planet has passed but
    whose next cusp it has not.
    """
    for index, house in enumerate(houses):
        start = house["longitude"]
        end = houses[(index + 1) % 12]["longitude"]

        # The span from start to end, measured forward round the circle.
        span = normalise(end - start)
        offset = normalise(body_longitude - start)

        if offset < span:
            return house["number"]

    return 1  # unreachable in practice, but never return None to the frontend


# --------------------------------------------------------------------------
# Step 4 — aspects
# --------------------------------------------------------------------------

def _skip_pair(first, second):
    """Pairs whose 'aspect' is true by definition, so it carries no information."""
    # The Nodes are always exactly opposite each other, and the Ascendant and
    # Midheaven are tied together by the geometry of the houses themselves.
    return {first["id"], second["id"]} in ({"north_node", "south_node"}, {"ascendant", "midheaven"})


def natal_orb(aspect_name, base_orb, first, second):
    """
    Orb policy for aspects inside one natal chart: the table's orb, widened by
    2° when the Sun or Moon is involved. By convention they are the loudest
    bodies in the chart.
    """
    if first["id"] in ("sun", "moon") or second["id"] in ("sun", "moon"):
        return base_orb + 2
    return base_orb


def find_aspect(first, second, include_minor, orb_policy=natal_orb):
    """
    Return the aspect between two points, or None. Pure geometry.

    `orb_policy(aspect_name, base_orb, first, second)` decides how wide each
    aspect may be (a negative orb excludes it);
    natal charts, synastry and transits each use their own policy, so the
    geometry is shared while the conventions stay separate and testable.
    """
    separation = angular_distance(first["longitude"], second["longitude"])
    involves_angle = first.get("kind") == "angle" or second.get("kind") == "angle"

    for name, exact_angle, base_orb, glyph, weight in ASPECTS:
        if weight == "minor" and (not include_minor or involves_angle):
            continue

        orb = orb_policy(name, base_orb, first, second)
        if orb < 0:
            continue
        difference = abs(separation - exact_angle)
        if difference <= orb:
            return {
                "aspect": name,
                "glyph": glyph,
                "weight": weight,
                "exact_angle": exact_angle,
                "actual_angle": round(separation, 2),
                "orb": round(difference, 2),
                # The unrounded orb, for ranking and for degree-level work.
                "orb_exact": difference,
                "orb_formatted": format_dms(difference),
                "allowed_orb": orb,
            }
    return None


def calculate_aspects(bodies, angles=None, include_minor=False):
    """
    Compare every point with every other point and record the meaningful
    angles. Each pair is checked once — Sun/Moon is the same as Moon/Sun.

    The Ascendant and Midheaven are included as aspect targets (only major
    aspects). The Descendant and IC are not, because an aspect to one of
    them is already an aspect to its opposite.
    """
    points = list(bodies) + [a for a in (angles or []) if a["id"] in ("ascendant", "midheaven")]
    found = []

    for first_index, first in enumerate(points):
        for second in points[first_index + 1:]:
            if _skip_pair(first, second):
                continue

            aspect = find_aspect(first, second, include_minor)
            if aspect is None:
                continue
            # Anything opposite the North Node is conjunct the South Node, so
            # report the axis once: via the North Node, plus conjunctions to
            # the South Node, which matter in their own right.
            if "south_node" in (first["id"], second["id"]) and aspect["aspect"] != "Conjunction":
                continue

            found.append({
                "id": f"{first['id']}__{second['id']}",
                "from": first["name"],
                "to": second["name"],
                "from_id": first["id"],
                "to_id": second["id"],
                **aspect,
                # How exact the aspect is, 0–1. Tight aspects are considered
                # much stronger, so the UI can rank by this.
                "strength": round(1 - (aspect["orb"] / aspect["allowed_orb"]), 3),
                # An aspect is "applying" when the faster body is still moving
                # towards exactness, and "separating" once past. Angles turn
                # with the Earth rather than moving along the zodiac, so the
                # idea is not applied to them.
                "phase": (
                    aspect_phase(first, second, aspect["exact_angle"])
                    if "speed" in first and "speed" in second else None
                ),
                "certainty": "certain",
            })

    found.sort(key=lambda item: item["orb_exact"])
    return found


def cross_aspects(points_a, points_b, orb_policy, include_minor=False):
    """
    Aspects between two different sets of points: person A's planets against
    person B's (synastry), or the sky now against a natal chart (transits).

    Unlike `calculate_aspects`, every pair is checked in both directions'
    sense (A's Sun to B's Moon is a different contact from A's Moon to B's
    Sun), and mirror points (South Node, Descendant, IC) are left to the
    caller to include or not.
    """
    found = []
    for first in points_a:
        for second in points_b:
            aspect = find_aspect(first, second, include_minor, orb_policy)
            if aspect is None:
                continue
            found.append({
                "from_id": first["id"],
                "to_id": second["id"],
                "from": first["name"],
                "to": second["name"],
                **aspect,
                "strength": round(1 - (aspect["orb_exact"] / aspect["allowed_orb"]), 3),
            })
    found.sort(key=lambda item: item["orb_exact"])
    return found


def aspect_phase(first, second, exact_angle):
    """
    Applying or separating?

    We nudge both bodies forward by a small slice of time using their known
    daily speeds, then ask whether the angle got closer to exact or further
    away. This is a numerical trick: no extra astronomy needed.
    """
    step = 0.01  # about fifteen minutes of a day

    now = abs(angular_distance(first["longitude"], second["longitude"]) - exact_angle)
    later = abs(
        angular_distance(
            first["longitude"] + first["speed"] * step,
            second["longitude"] + second["speed"] * step,
        ) - exact_angle
    )

    return "applying" if later < now else "separating"


def pair_separations(points):
    """
    The plain angular distance between every pair of points, so the frontend
    can say "Venus and Saturn are 47° apart, which is not an aspect" without
    doing any astronomy itself.
    """
    result = {}
    for index, first in enumerate(points):
        for second in points[index + 1:]:
            key = "__".join(sorted((first["id"], second["id"])))
            result[key] = round(angular_distance(first["longitude"], second["longitude"]), 2)
    return result


# --------------------------------------------------------------------------
# Step 5 — patterns worth naming
# --------------------------------------------------------------------------

def summarise_balance(bodies):
    """
    Count how the ten planets distribute across elements and modalities.
    The Nodes and Chiron are points, not planets, so they are left out.
    """
    counted = [b for b in bodies if b["id"] not in ("north_node", "south_node", "chiron")]

    elements = {key: 0 for key in ELEMENTS}
    modalities = {key: 0 for key in MODALITIES}

    for body in counted:
        if body["element"]:
            elements[body["element"]] += 1
        if body["modality"]:
            modalities[body["modality"]] += 1

    return {"elements": elements, "modalities": modalities, "total": len(counted)}


# --------------------------------------------------------------------------
# Unknown birth time
# --------------------------------------------------------------------------

def day_range_check(bodies, aspects, date_string, timezone_name, include_minor):
    """
    Without a birth time we calculate for local noon, then also for the very
    start and end of that day. Anything that changes across the day is marked
    uncertain rather than presented as fact:

      - a body whose sign differs between midnight and midnight (usually the
        Moon, which moves about 13° a day), and
      - an aspect that is not within orb at both ends of the day.
    """
    zone = ZoneInfo(timezone_name)
    year, month, day = (int(part) for part in date_string.split("-"))
    start = datetime(year, month, day, 0, 0, tzinfo=zone)
    end = start + timedelta(hours=23, minutes=59)

    edges = []
    for moment in (start, end):
        julian_day, _ = to_julian_day(moment)
        edges.append({b["id"]: b for b in calculate_bodies(julian_day)})

    for body in bodies:
        signs = []
        for edge in edges:
            sign = edge[body["id"]]["sign"]
            if sign not in signs:
                signs.append(sign)
        if body["sign"] not in signs:
            signs.insert(1, body["sign"])
        body["possible_signs"] = signs
        body["sign_uncertain"] = len(signs) > 1
        body["day_range"] = [edges[0][body["id"]]["formatted"], edges[1][body["id"]]["formatted"]]

    for aspect in aspects:
        holds_all_day = all(
            find_aspect(edge[aspect["from_id"]], edge[aspect["to_id"]], include_minor)
            and find_aspect(edge[aspect["from_id"]], edge[aspect["to_id"]], include_minor)["aspect"] == aspect["aspect"]
            for edge in edges
        )
        aspect["certainty"] = "certain" if holds_all_day else "uncertain"


# --------------------------------------------------------------------------
# The one function the web layer actually calls
# --------------------------------------------------------------------------

def calculate_chart(date, time, timezone, latitude, longitude,
                    house_system="placidus", include_minor_aspects=False,
                    time_known=True, fold=0):
    """
    Run the whole pipeline and return one JSON-ready dictionary.

    time_known=False calculates for local noon, leaves out the houses and
    angles (they depend entirely on the exact time), and marks anything that
    could differ across the day as uncertain.

    Results are cached in memory by their inputs, so the same chart used in
    a natal view, a synastry and a transit view is calculated once. Callers
    get their own copy, so adding fields to it cannot leak into the cache.
    Nothing is written to disk.
    """
    result = _cached_chart(
        date, time if time_known else None, timezone, float(latitude), float(longitude),
        house_system, bool(include_minor_aspects), bool(time_known), int(fold),
    )
    return copy.deepcopy(result)


CHART_CACHE_SIZE = 256


@lru_cache(maxsize=CHART_CACHE_SIZE)
def _cached_chart(*args):
    return _calculate_chart(*args)


def chart_cache_info():
    return _cached_chart.cache_info()


def _calculate_chart(date, time, timezone, latitude, longitude,
                     house_system, include_minor_aspects, time_known, fold):
    if house_system not in HOUSE_SYSTEMS:
        raise ChartInputError(f"Unknown house system: {house_system}")

    use_ephemeris_files()
    notes = []
    effective_time = time if time_known else "12:00"
    local_moment, time_status = resolve_local_time(date, effective_time, timezone, fold)

    if time_known and time_status == "nonexistent":
        notes.append({
            "code": "nonexistent_time",
            "message": (
                f"{time} did not exist on {date} in {timezone}: the clocks jumped "
                "forward for daylight saving. It has been read as the time shown "
                "before the change, which is the same moment as one hour later on "
                "the new clock. Please check the birth record."
            ),
        })
    if time_known and time_status == "ambiguous":
        notes.append({
            "code": "ambiguous_time",
            "message": (
                f"{time} happened twice on {date} in {timezone}, because the clocks "
                "went back. The "
                + ("first (daylight-saving) occurrence" if fold == 0 else "second (standard-time) occurrence")
                + " is used. You can switch to the other one."
            ),
        })

    julian_day, utc_moment = to_julian_day(local_moment)

    bodies = calculate_bodies(julian_day, notes)
    for body in bodies:
        if body["id"] in GENERATIONAL_BODIES:
            body["sign_period"] = sign_period(julian_day, body["id"])

    houses, angles, used_system_key, system_name = [], [], house_system, None
    if time_known:
        houses, angles, used_system_key, system_name = calculate_houses(
            julian_day, latitude, longitude, house_system, notes
        )
        # Houses are calculated after the bodies, so we attach them afterwards.
        for body in bodies:
            body["house"] = assign_house(body["longitude"], houses)
        for angle in angles:
            angle["house"] = assign_house(angle["longitude"], houses)
    else:
        for body in bodies:
            body["house"] = None
        notes.append({
            "code": "time_unknown",
            "message": (
                "Without a birth time, the Ascendant, Midheaven and houses cannot be "
                "calculated, so they are left out. Planets are shown for noon; "
                "anything that changes during the day is marked as uncertain."
            ),
        })

    aspects = calculate_aspects(bodies, angles, include_minor=include_minor_aspects)

    if not time_known:
        day_range_check(bodies, aspects, date, timezone, include_minor_aspects)

    return {
        "input": {
            "date": date,
            "time": time if time_known else None,
            "time_known": time_known,
            "timezone": timezone,
            "latitude": latitude,
            "longitude": longitude,
            "house_system": system_name,
            "house_system_key": used_system_key if time_known else None,
        },
        # Showing the working is part of the point of this project, so the raw
        # astronomical inputs go out with the results.
        "computation": {
            "local": local_moment.strftime("%Y-%m-%d %H:%M"),
            "utc": utc_moment.strftime("%Y-%m-%d %H:%M UTC"),
            "julian_day": round(julian_day, 6),
            "time_status": time_status if time_known else "unknown",
            "ephemeris": "Swiss Ephemeris (Moshier; Chiron from seas_18)",
            **describe_offset(local_moment),
        },
        "bodies": bodies,
        "houses": houses,
        "angles": angles,
        "aspects": aspects,
        "separations": pair_separations(bodies + angles),
        "balance": summarise_balance(bodies),
        "notes": notes,
    }


# --------------------------------------------------------------------------
# The sky at any moment (for transits)
# --------------------------------------------------------------------------

def julian_day_utc(moment):
    """Julian Day for an aware datetime (any zone) or a naive one taken as UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt_timezone.utc)
    utc = moment.astimezone(dt_timezone.utc)
    hours = utc.hour + utc.minute / 60 + (utc.second + utc.microsecond / 1e6) / 3600
    return swe.julday(utc.year, utc.month, utc.day, hours)


def datetime_from_julian_day(julian_day):
    """The UTC datetime of a Julian Day, to the second."""
    year, month, day, hours = swe.revjul(julian_day)
    return datetime(year, month, day, tzinfo=dt_timezone.utc) + timedelta(seconds=round(hours * 3600))


def sky_at(moment):
    """
    Where every body is at one moment, seen from the Earth's centre. No houses:
    those belong to a place, and the transit sky is compared with each
    person's own natal houses instead.
    """
    use_ephemeris_files()
    julian_day = julian_day_utc(moment)
    notes = []
    bodies = calculate_bodies(julian_day, notes)
    return {
        "utc": datetime_from_julian_day(julian_day).strftime("%Y-%m-%d %H:%M UTC"),
        "julian_day": julian_day,
        "bodies": bodies,
        "aspects": calculate_aspects(bodies),
        "notes": notes,
    }


def positions_at(julian_day, body_keys):
    """
    Longitude and speed for a few bodies only. Used in tight loops (transit
    timelines step through hundreds of days), so it skips everything else.
    """
    result = {}
    for key, _name, body_id, _glyph in BODIES:
        if key in body_keys:
            result[key] = body_longitude(julian_day, key, body_id)
    return result


# Running `python chart.py` directly prints a sample chart, so you can test
# the maths without starting a web server at all.
if __name__ == "__main__":
    import json
    import sys

    # The Windows console defaults to an encoding without the planet glyphs.
    sys.stdout.reconfigure(encoding="utf-8")

    sample = calculate_chart(
        date="1995-06-15",
        time="14:30",
        timezone="Europe/Berlin",
        latitude=49.1427,
        longitude=9.2109,
    )
    print(json.dumps(sample, indent=2, ensure_ascii=False))
