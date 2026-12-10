"""
chart.py — the calculation core of the project.

This file knows nothing about the web. It takes birth data in, and returns a
plain Python dictionary out. That separation matters: you can test this file
from the terminal, and later swap Flask for FastAPI (or call it from a Java
service) without touching a single line here.

The astronomy is done by the Swiss Ephemeris (`pyswisseph`), which is the same
engine most serious astrology software uses. We use its built-in "Moshier"
mode, which needs no downloaded data files and is accurate to roughly one
arcsecond between 1800 and 2100 — far beyond what astrology needs.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import swisseph as swe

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

# The bodies we calculate, in traditional order. swe.SUN, swe.MOON etc. are
# just integer IDs the ephemeris library uses internally.
BODIES = [
    ("Sun", swe.SUN, "☉"),
    ("Moon", swe.MOON, "☽"),
    ("Mercury", swe.MERCURY, "☿"),
    ("Venus", swe.VENUS, "♀"),
    ("Mars", swe.MARS, "♂"),
    ("Jupiter", swe.JUPITER, "♃"),
    ("Saturn", swe.SATURN, "♄"),
    ("Uranus", swe.URANUS, "♅"),
    ("Neptune", swe.NEPTUNE, "♆"),
    ("Pluto", swe.PLUTO, "♇"),
    ("North Node", swe.TRUE_NODE, "☊"),
]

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


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def normalise(degrees):
    """Wrap any angle into the 0–360 range. -10 becomes 350, 370 becomes 10."""
    return degrees % 360


def split_position(longitude):
    """
    Turn an absolute zodiac longitude (0–360) into the parts astrologers use.

    83.95 -> Gemini, 23 degrees, 57 minutes.
    """
    longitude = normalise(longitude)
    sign_index = int(longitude // 30)          # which 30° slice we are in
    degrees_in_sign = longitude % 30           # how far into that slice
    whole_degrees = int(degrees_in_sign)
    minutes = round((degrees_in_sign - whole_degrees) * 60)

    # Rounding 59.7 minutes up to 60 would print "23°60'", so roll it over.
    if minutes == 60:
        minutes = 0
        whole_degrees += 1

    return {
        "sign": SIGNS[sign_index],
        "sign_glyph": SIGN_GLYPHS[sign_index],
        "sign_index": sign_index,
        "degree": whole_degrees,
        "minute": minutes,
        "formatted": f"{whole_degrees}° {SIGNS[sign_index][:3]} {minutes:02d}'",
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

def to_julian_day(date_string, time_string, timezone_name):
    """
    Astronomy does not use calendars and time zones. It uses the Julian Day:
    one continuous count of days since 4713 BC. Every calculation below needs
    this number, so this conversion is the real first step of any chart.

    date_string: "1995-06-15"
    time_string: "14:30"
    timezone_name: an IANA name such as "Europe/Berlin"
    """
    year, month, day = (int(part) for part in date_string.split("-"))
    hour, minute = (int(part) for part in time_string.split(":"))

    # Build the moment as the person actually experienced it, in their zone.
    local_moment = datetime(
        year, month, day, hour, minute, tzinfo=ZoneInfo(timezone_name)
    )
    # ZoneInfo handles daylight saving for us — this is why we do not just
    # add a fixed offset by hand. A July birth and a January birth in Berlin
    # are offset from UTC by different amounts.
    utc_moment = local_moment.astimezone(ZoneInfo("UTC"))

    decimal_hours = utc_moment.hour + utc_moment.minute / 60
    julian_day = swe.julday(
        utc_moment.year, utc_moment.month, utc_moment.day, decimal_hours
    )

    return julian_day, utc_moment


# --------------------------------------------------------------------------
# Step 2 — where the planets were
# --------------------------------------------------------------------------

def calculate_bodies(julian_day):
    """Ask the ephemeris for each body's zodiac longitude at that moment."""
    # FLG_MOSEPH picks the built-in ephemeris (no data files needed).
    # FLG_SPEED also returns how fast the body is moving, which is how we
    # detect retrograde motion.
    flags = swe.FLG_MOSEPH | swe.FLG_SPEED

    bodies = []
    for name, body_id, glyph in BODIES:
        # calc_ut returns six values: longitude, latitude, distance, and the
        # speed of each of those. We only need the first and the fourth.
        values, _status = swe.calc_ut(julian_day, body_id, flags)
        longitude, daily_speed = values[0], values[3]

        position = split_position(longitude)
        bodies.append({
            "name": name,
            "glyph": glyph,
            "longitude": round(normalise(longitude), 4),
            "speed": round(daily_speed, 4),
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
    north = next(b for b in bodies if b["name"] == "North Node")
    south_longitude = normalise(north["longitude"] + 180)
    bodies.append({
        "name": "South Node",
        "glyph": "☋",
        "longitude": round(south_longitude, 4),
        "speed": north["speed"],
        "retrograde": north["retrograde"],
        "element": classify(split_position(south_longitude)["sign"], ELEMENTS),
        "modality": classify(split_position(south_longitude)["sign"], MODALITIES),
        "dignities": [],
        **split_position(south_longitude),
    })

    return bodies


def find_dignities(planet, sign):
    """
    Essential dignity: how comfortable a planet is in the sign it lands in.

    Rather than hard-coding four tables, we derive two of them. Detriment is
    always the sign opposite the one a planet rules; fall is always opposite
    its exaltation. Less data to keep correct, and it shows the symmetry.
    """
    if planet not in RULERSHIPS.values() and planet not in EXALTATIONS.values():
        return []  # Uranus, Neptune, Pluto and the Nodes have no traditional dignity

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

def calculate_houses(julian_day, latitude, longitude, system_key):
    """
    Houses divide the sky by where the Earth was turned at that moment, so
    unlike planets they depend on birth *place* and are very sensitive to
    birth *time* — the whole frame rotates about 1° every four minutes.

    Different house systems slice the sky differently. This is genuinely
    contested territory, which is exactly why the site should let people
    switch between systems instead of silently picking one.
    """
    system_code, system_name = HOUSE_SYSTEMS[system_key]
    cusps, ascmc = swe.houses(julian_day, latitude, longitude, system_code)

    houses = []
    for number, cusp_longitude in enumerate(cusps, start=1):
        houses.append({
            "number": number,
            "longitude": round(normalise(cusp_longitude), 4),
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
        {"name": name, "longitude": round(normalise(value), 4), **split_position(value)}
        for name, value in angles.items()
    ]

    return houses, formatted_angles, system_name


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

def calculate_aspects(bodies, include_minor=True):
    """
    Compare every body with every other body and record the meaningful angles.

    The nested loop uses `bodies[index + 1:]` so each pair is checked once —
    Sun/Moon is the same aspect as Moon/Sun, and we do not want it twice.
    """
    found = []

    for first_index, first in enumerate(bodies):
        for second in bodies[first_index + 1:]:
            # The Nodes are always exactly opposite each other by definition,
            # so that "opposition" carries no information. Skip it.
            if {first["name"], second["name"]} == {"North Node", "South Node"}:
                continue

            separation = angular_distance(first["longitude"], second["longitude"])

            for name, exact_angle, base_orb, glyph, weight in ASPECTS:
                if weight == "minor" and not include_minor:
                    continue

                orb = base_orb
                # The Sun and Moon are given wider orbs by convention — they
                # are the loudest bodies in the chart.
                if first["name"] in ("Sun", "Moon") or second["name"] in ("Sun", "Moon"):
                    orb += 2

                difference = abs(separation - exact_angle)
                if difference <= orb:
                    found.append({
                        "from": first["name"],
                        "to": second["name"],
                        "aspect": name,
                        "glyph": glyph,
                        "weight": weight,
                        "exact_angle": exact_angle,
                        "actual_angle": round(separation, 2),
                        "orb": round(difference, 2),
                        "allowed_orb": orb,
                        # How exact the aspect is, 0–1. Tight aspects are
                        # considered much stronger, so the UI can rank by this.
                        "strength": round(1 - (difference / orb), 3),
                        # An aspect is "applying" when the faster body is still
                        # moving towards exactness, and "separating" once past.
                        "phase": aspect_phase(first, second, exact_angle),
                    })
                    break  # a pair can only hold one aspect at a time

    found.sort(key=lambda item: item["orb"])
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


# --------------------------------------------------------------------------
# Step 5 — patterns worth naming
# --------------------------------------------------------------------------

def summarise_balance(bodies):
    """
    Count how the seven traditional planets plus the outer ones distribute
    across elements and modalities. This is the sort of overview most free
    sites skip, and it costs almost nothing to compute.
    """
    counted = [b for b in bodies if b["name"] not in ("North Node", "South Node")]

    elements = {key: 0 for key in ELEMENTS}
    modalities = {key: 0 for key in MODALITIES}

    for body in counted:
        if body["element"]:
            elements[body["element"]] += 1
        if body["modality"]:
            modalities[body["modality"]] += 1

    return {"elements": elements, "modalities": modalities, "total": len(counted)}


# --------------------------------------------------------------------------
# The one function the web layer actually calls
# --------------------------------------------------------------------------

def calculate_chart(date, time, timezone, latitude, longitude,
                    house_system="placidus", include_minor_aspects=True):
    """Run the whole pipeline and return one JSON-ready dictionary."""

    if house_system not in HOUSE_SYSTEMS:
        raise ValueError(f"Unknown house system: {house_system}")

    julian_day, utc_moment = to_julian_day(date, time, timezone)

    bodies = calculate_bodies(julian_day)
    houses, angles, system_name = calculate_houses(
        julian_day, latitude, longitude, house_system
    )

    # Houses are calculated after the bodies, so we attach them afterwards.
    for body in bodies:
        body["house"] = assign_house(body["longitude"], houses)

    aspects = calculate_aspects(bodies, include_minor=include_minor_aspects)

    return {
        "input": {
            "date": date,
            "time": time,
            "timezone": timezone,
            "latitude": latitude,
            "longitude": longitude,
            "house_system": system_name,
        },
        # Showing the working is the whole point of this project, so the raw
        # astronomical inputs go out with the results.
        "computation": {
            "utc": utc_moment.strftime("%Y-%m-%d %H:%M UTC"),
            "julian_day": round(julian_day, 6),
            "ephemeris": "Swiss Ephemeris (Moshier)",
        },
        "bodies": bodies,
        "houses": houses,
        "angles": angles,
        "aspects": aspects,
        "balance": summarise_balance(bodies),
    }


# Running `python chart.py` directly prints a sample chart, so you can test
# the maths without starting a web server at all.
if __name__ == "__main__":
    import json

    sample = calculate_chart(
        date="1995-06-15",
        time="14:30",
        timezone="Europe/Berlin",
        latitude=49.1427,
        longitude=9.2109,
    )
    print(json.dumps(sample, indent=2, ensure_ascii=False))
