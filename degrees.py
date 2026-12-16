"""
degrees.py — degree-level techniques, as conventions applied to a longitude.

Like chart.py, this file has no words of interpretation in it. It answers
mechanical questions: "under convention X, what does 137.5356° map to?"
The meanings live in interpretations/content/degrees.json.

Several unrelated traditions all work "by degree", and they disagree about
how to count, so each technique records its own convention and the
interface shows which one produced a result. None of them changes a
placement's sign or house.

Counting conventions used below
-------------------------------
A longitude of 17°32' Leo can be described two ways:

  * the whole degree shown, 17 (truncated: the planet has passed 17°), or
  * the ordinal degree, the 18th degree of Leo (it is inside the span
    17°00'00"–17°59'59", which is the eighteenth one-degree span).

Degree theory and critical degrees use the whole degree shown. Sabian
symbols use the ordinal degree. Each function says which.
"""

from chart import SIGNS, dms, normalise

MODALITY_OF = {
    "Aries": "Cardinal", "Cancer": "Cardinal", "Libra": "Cardinal", "Capricorn": "Cardinal",
    "Taurus": "Fixed", "Leo": "Fixed", "Scorpio": "Fixed", "Aquarius": "Fixed",
    "Gemini": "Mutable", "Virgo": "Mutable", "Sagittarius": "Mutable", "Pisces": "Mutable",
}
ELEMENT_OF = {
    "Aries": "Fire", "Leo": "Fire", "Sagittarius": "Fire",
    "Taurus": "Earth", "Virgo": "Earth", "Capricorn": "Earth",
    "Gemini": "Air", "Libra": "Air", "Aquarius": "Air",
    "Cancer": "Water", "Scorpio": "Water", "Pisces": "Water",
}


def whole_degree(longitude):
    """The whole degree shown within the sign, 0–29 (truncated, never rounded)."""
    return dms(normalise(longitude) % 30)[0]


def sign_of(longitude):
    return SIGNS[int(normalise(longitude) // 30)]


# --------------------------------------------------------------------------
# Degree theory (the modern "degree theory" method)
# --------------------------------------------------------------------------

DEGREE_THEORY_CONVENTION = (
    "Modern 'degree theory': the whole degree shown (17°32' counts as 17) "
    "is matched to a sign by counting from Aries = 1 and repeating every 12: "
    "1, 13, 25 Aries; 2, 14, 26 Taurus; 3, 15, 27 Gemini; 4, 16, 28 Cancer; "
    "5, 17, 29 Leo; 6, 18 Virgo; 7, 19 Libra; 8, 20 Scorpio; 9, 21 Sagittarius; "
    "10, 22 Capricorn; 11, 23 Aquarius; 0, 12, 24 Pisces."
)


def degree_theory_sign(degree):
    """The sign a whole degree (0–29) is associated with in degree theory."""
    if not 0 <= degree <= 29:
        raise ValueError("degree must be 0–29")
    return SIGNS[(degree - 1) % 12]


def degrees_for_sign(sign):
    """All whole degrees degree theory associates with a sign: Leo -> [5, 17, 29]."""
    return [d for d in range(30) if degree_theory_sign(d) == sign]


# --------------------------------------------------------------------------
# Critical degrees
# --------------------------------------------------------------------------

# The traditional set, derived from the boundaries of the 28 lunar mansions
# and grouped by the modality of the sign. Matched on the whole degree shown.
CRITICAL_DEGREES = {
    "Cardinal": (0, 13, 26),
    "Fixed": (8, 9, 21, 22),
    "Mutable": (4, 17),
}

CRITICAL_CONVENTION = (
    "Traditional critical degrees, from the boundaries of the 28 lunar mansions, "
    "by the modality of the sign: cardinal signs 0°, 13°, 26°; fixed signs 8°, 9°, "
    "21°, 22°; mutable signs 4°, 17°. Matched on the whole degree shown, without an orb."
)


def critical_degree(longitude):
    """Whether a position is on a traditional critical degree for its sign's modality."""
    sign = sign_of(longitude)
    modality = MODALITY_OF[sign]
    degree = whole_degree(longitude)
    return {
        "is_critical": degree in CRITICAL_DEGREES[modality],
        "modality": modality,
        "degrees_for_modality": list(CRITICAL_DEGREES[modality]),
    }


# --------------------------------------------------------------------------
# Where in the sign: initial, anaretic, early/middle/late, decans
# --------------------------------------------------------------------------

def sign_phase(longitude):
    """
    Early (0°–9°59'), middle (10°–19°59') or late (20°–29°59') in the sign.
    The same thirds as the decans, described in plain terms.
    """
    degree = whole_degree(longitude)
    return "early" if degree < 10 else "middle" if degree < 20 else "late"


# The Chaldean order of the seven classical planets, slowest to fastest.
CHALDEAN_ORDER = ["Saturn", "Jupiter", "Mars", "Sun", "Venus", "Mercury", "Moon"]


def decan(longitude):
    """
    Which third of the sign (1, 2, 3), with its ruler in two common systems:

      * triplicity decans: the three signs of the same element, starting with
        the sign itself (Leo: Leo, Sagittarius, Aries), each ruled by that
        sign's traditional ruler;
      * Chaldean faces: Mars rules the first ten degrees of Aries, then each
        following face takes the next planet in the Chaldean order.
    """
    longitude = normalise(longitude)
    sign_index = int(longitude // 30)
    number = whole_degree(longitude) // 10 + 1

    element_signs = [s for i, s in enumerate(SIGNS) if i % 4 == sign_index % 4]
    start = element_signs.index(SIGNS[sign_index])
    triplicity_sign = element_signs[(start + number - 1) % 3]

    face_index = sign_index * 3 + (number - 1)            # 0–35 from Aries 0°
    mars_start = CHALDEAN_ORDER.index("Mars")
    face_ruler = CHALDEAN_ORDER[(mars_start + face_index) % 7]

    return {
        "number": number,
        "triplicity_sign": triplicity_sign,
        "face_ruler": face_ruler,
    }


# --------------------------------------------------------------------------
# Sabian symbols
# --------------------------------------------------------------------------

SABIAN_CONVENTION = (
    "Sabian symbols number the degrees of each sign 1–30. Any position past a "
    "whole degree belongs to the next one: 17°32' Leo is 'Leo 18'. A position "
    "exactly on a whole degree (to the arcsecond) belongs to that degree, and "
    "0°00'00\" counts as degree 1."
)


def sabian_degree(longitude):
    """
    Sabian degree in the standard 'round up' convention.
    Returns the sign, its degree 1–30, and the absolute index 1–360.
    """
    longitude = normalise(longitude)
    sign_index = int(longitude // 30)
    whole, minutes, seconds = dms(longitude - sign_index * 30)
    if minutes == 0 and seconds == 0:
        number = max(whole, 1)       # exactly on a degree line
    else:
        number = whole + 1           # partway through: the next degree
    return {
        "sign": SIGNS[sign_index],
        "degree": number,
        "index": sign_index * 30 + number,
        "label": f"{SIGNS[sign_index]} {number}",
    }


# --------------------------------------------------------------------------
# One record per point
# --------------------------------------------------------------------------

def degree_profile(longitude):
    """Every degree technique for one longitude, each tagged by convention."""
    degree = whole_degree(longitude)
    sign = sign_of(longitude)
    theory_sign = degree_theory_sign(degree)
    return {
        "whole_degree": degree,
        "degree_theory": {
            "degree": degree,
            "sign": theory_sign,
            "same_as_placement": theory_sign == sign,
            "same_element": ELEMENT_OF[theory_sign] == ELEMENT_OF[sign],
        },
        "critical": critical_degree(longitude),
        "anaretic": degree == 29,
        "initial": degree == 0,
        "phase": sign_phase(longitude),
        "decan": decan(longitude),
        "sabian": sabian_degree(longitude),
    }


CONVENTIONS = {
    "degree_theory": DEGREE_THEORY_CONVENTION,
    "critical": CRITICAL_CONVENTION,
    "sabian": SABIAN_CONVENTION,
    "anaretic": "The anaretic degree is 29° of any sign (29°00'–29°59'), the last whole degree before the sign changes.",
    "initial": "The initial degree is 0° of any sign (0°00'–0°59'), the first whole degree.",
    "phase": "Early 0°–9°59', middle 10°–19°59', late 20°–29°59' of the sign.",
    "decan": "Decans are thirds of a sign (0°–9°59', 10°–19°59', 20°–29°59'). Two rulership systems are shown: triplicity (signs of the same element) and Chaldean faces.",
}


def annotate(points):
    """Attach a degree profile to every point that has a longitude (in place)."""
    for point in points:
        point["degrees"] = degree_profile(point["longitude"])
    return points
