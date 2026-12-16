"""
app.py — the web layer.

Deliberately thin. Its only jobs are: serve the page, accept a request,
validate it, hand the numbers to the modules that do the work, and send JSON
back.

    chart.py           astronomy and astrology maths   (no web, no words)
    places.py          place search and time zones     (no maths)
    interpretations/   words, built from chart data    (no maths)
"""

import os
import re
from datetime import date as Date, datetime, timedelta, timezone as dt_timezone

from flask import Flask, jsonify, request, send_from_directory

from chart import HOUSE_SYSTEMS, ChartInputError, calculate_chart, describe_offset, resolve_local_time, sky_at
from degrees import CONVENTIONS as DEGREE_CONVENTIONS, annotate as annotate_degrees
from interpretations import build_readings, glossary
from interpretations.synastry_readings import RELATIONSHIP_TYPES, build_synastry_readings, relationship_types
from interpretations.transit_readings import (house_lines as transit_house_lines,
                                              relationship_readings as relationship_transit_readings,
                                              timeline_reading, transit_content, transit_items)
from synastry import compare as compare_charts
import transits
from places import PlaceSearchError, search_places, timezone_for
import accounts

app = Flask(__name__, static_folder="static", static_url_path="")

DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_PATTERN = re.compile(r"^\d{2}:\d{2}(:\d{2})?$")
# The planets are accurate 1800–2100 in Moshier mode; Chiron's file covers 1800–2399.
EARLIEST_YEAR, LATEST_YEAR = 1800, 2100


def error(message, status=400, **extra):
    return jsonify({"error": message, **extra}), status


def parse_coordinates(source):
    """Latitude and longitude as floats, or an error message."""
    try:
        latitude = float(source.get("latitude"))
        longitude = float(source.get("longitude"))
    except (TypeError, ValueError):
        return None, None, "Latitude and longitude must be numbers."
    if not -90 <= latitude <= 90:
        return None, None, "Latitude must be between -90 and 90."
    if not -180 <= longitude <= 180:
        return None, None, "Longitude must be between -180 and 180."
    return latitude, longitude, None


def validate_date(value):
    if not isinstance(value, str) or not DATE_PATTERN.match(value):
        return "Please enter a date as YYYY-MM-DD."
    try:
        parsed = Date.fromisoformat(value)
    except ValueError:
        return f"{value} is not a real calendar date."
    if not EARLIEST_YEAR <= parsed.year <= LATEST_YEAR:
        return f"Dates between {EARLIEST_YEAR} and {LATEST_YEAR} are supported."
    return None


@app.route("/")
def index():
    """Serve the single HTML page. Everything else happens over the API."""
    return send_from_directory("static", "index.html")


@app.route("/api/places")
def places_endpoint():
    """Autocomplete for birthplaces: ?q=recife"""
    query = (request.args.get("q") or "").strip()
    if len(query) < 2:
        return jsonify({"results": []})
    if len(query) > 100:
        return error("Search text is too long.")
    try:
        return jsonify({"results": search_places(query)})
    except PlaceSearchError as failure:
        # 503 tells the frontend to offer manual coordinates instead.
        return error(str(failure), 503, fallback="manual")


@app.route("/api/timezone", methods=["GET", "POST"])
def timezone_endpoint():
    """
    Which clock was in use at this place on this date and time?
    POST {latitude, longitude, date: YYYY-MM-DD, time: HH:MM, fold}

    Lets the form confirm the offset (and warn about daylight-saving gaps)
    before the chart is calculated. The page uses POST so a birth date and
    time never sit in a URL (and so never in access logs); GET with the same
    query parameters still works for scripts.
    """
    source = request.args
    if request.method == "POST":
        source = request.get_json(silent=True)
        if not isinstance(source, dict):
            return error("Send the place and date as JSON.")
    latitude, longitude, problem = parse_coordinates(source)
    if problem:
        return error(problem)
    zone = timezone_for(latitude, longitude)
    result = {"timezone": zone}

    date_value = source.get("date")
    if date_value and not validate_date(date_value):
        time_value = source.get("time") or "12:00"
        if not isinstance(time_value, str) or not TIME_PATTERN.match(time_value):
            return error("Please enter a time as HH:MM.")
        try:
            fold = 1 if str(source.get("fold")) == "1" else 0
            local, status = resolve_local_time(date_value, time_value, zone, fold)
        except ChartInputError as failure:
            return error(str(failure))
        result.update(describe_offset(local), time_status=status)
    return jsonify(result)


class BirthDataError(ValueError):
    """Birth data the user needs to correct. The message is shown to them."""


def parse_birth(payload, who=None):
    """
    Validate one person's birth data and return keyword arguments for
    calculate_chart. Shared by every endpoint that takes a person, so the
    rules are identical for natal charts, synastry and transits.

    Required: date, latitude, longitude, and time unless time_known is false.
    Optional: timezone (otherwise found from the coordinates), house_system,
    fold (0 or 1, for clock times that happened twice).
    """
    prefix = f"{who}: " if who else ""
    if not isinstance(payload, dict):
        raise BirthDataError(f"{prefix}send the birth data as a JSON object.")

    # Never trust what arrives from the browser. Check it before using it.
    # Note `is None` rather than falsiness: latitude 0 is a real place.
    time_known = payload.get("time_known", True) is not False
    required = ["date", "latitude", "longitude"] + (["time"] if time_known else [])
    missing = [field for field in required if payload.get(field) in (None, "")]
    if missing:
        raise BirthDataError(f"{prefix}Missing fields: {', '.join(missing)}")

    problem = validate_date(payload["date"])
    if problem:
        raise BirthDataError(prefix + problem)
    if time_known and not TIME_PATTERN.match(str(payload["time"])):
        raise BirthDataError(f"{prefix}Please enter a time as HH:MM.")

    latitude, longitude, problem = parse_coordinates(payload)
    if problem:
        raise BirthDataError(prefix + problem)

    house_system = payload.get("house_system") or "placidus"
    if house_system not in HOUSE_SYSTEMS:
        raise BirthDataError(f"{prefix}Unknown house system: {house_system}")

    timezone = payload.get("timezone") or timezone_for(latitude, longitude)
    return {
        "date": payload["date"],
        "time": payload.get("time") if time_known else None,
        "timezone": timezone,
        "latitude": latitude,
        "longitude": longitude,
        "house_system": house_system,
        "include_minor_aspects": bool(payload.get("include_minor_aspects", False)),
        "time_known": time_known,
        "fold": 1 if payload.get("fold") in (1, "1") else 0,
    }


def build_natal(payload, who=None, readings=True):
    """Parse, calculate (cached), attach degree profiles and, optionally, readings."""
    arguments = parse_birth(payload, who)
    try:
        chart = calculate_chart(**arguments)
    except ChartInputError as failure:
        raise BirthDataError((f"{who}: " if who else "") + str(failure)) from failure
    for field in ("place", "name"):
        if isinstance(payload.get(field), str):
            chart["input"][field] = payload[field].strip()[:200]
    annotate_degrees(chart["bodies"] + chart["angles"])
    if readings:
        chart["readings"] = build_readings(chart)
    return chart


@app.route("/api/chart", methods=["POST"])
def chart_endpoint():
    """Accept birth data as JSON, return the chart plus its readings as JSON."""
    try:
        chart = build_natal(request.get_json(silent=True))
    except BirthDataError as failure:
        return error(str(failure))
    chart["glossary"] = glossary()
    chart["degree_conventions"] = DEGREE_CONVENTIONS
    return jsonify(chart)


def person_name(payload, fallback):
    name = payload.get("name") if isinstance(payload, dict) else None
    if not isinstance(name, str) or not name.strip():
        return fallback
    return " ".join(name.split())[:60]


@app.route("/api/relationship-types")
def relationship_types_endpoint():
    return jsonify(relationship_types())


@app.route("/api/synastry", methods=["POST"])
def synastry_endpoint():
    """
    Compare two people. Body: {a: birth data, b: birth data,
    relationship_type, include_minor_aspects, readings_only}.

    Each chart is calculated on its own (and cached), so changing only the
    relationship type re-uses both charts and the comparison: send
    readings_only=true to get just the new words.
    """
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return error("Send both people's birth data as a JSON object.")
    rtype = payload.get("relationship_type") or "general"
    if rtype not in RELATIONSHIP_TYPES:
        return error(f"Unknown relationship type: {rtype}")
    try:
        resolved_a = resolve_person(payload.get("a"))
        resolved_b = resolve_person(payload.get("b"))
        names = (person_name(resolved_a, "Person A"), person_name(resolved_b, "Person B"))
        chart_a = build_natal(resolved_a, who=names[0])
        chart_b = build_natal(resolved_b, who=names[1])
    except BirthDataError as failure:
        return error(str(failure))
    except LookupError as failure:
        return error(str(failure), 404)

    comparison = compare_charts(chart_a, chart_b, include_minor=bool(payload.get("include_minor_aspects")))
    readings = build_synastry_readings(chart_a, chart_b, comparison, names, rtype)
    if payload.get("readings_only"):
        return jsonify({"readings": readings})
    return jsonify({
        "names": {"a": names[0], "b": names[1]},
        "a": chart_a,
        "b": chart_b,
        "synastry": comparison,
        "readings": readings,
        "relationship_types": relationship_types(),
        "glossary": glossary(),
        "degree_conventions": DEGREE_CONVENTIONS,
    })


def parse_moment(value):
    """
    An ISO date-time from the browser ('2026-12-16T09:30Z' or with an
    offset), or now when absent. Naive values are taken as UTC. The sky is
    always calculated for the real current moment unless a date is chosen.
    """
    if value in (None, ""):
        return datetime.now(dt_timezone.utc)
    if not isinstance(value, str) or len(value) > 40:
        raise BirthDataError("Send the date as an ISO date-time, e.g. 2026-12-16T09:30Z.")
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as failure:
        raise BirthDataError(f"{value} is not a valid date-time.") from failure
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=dt_timezone.utc)
    if not EARLIEST_YEAR <= moment.year <= LATEST_YEAR - 1:
        raise BirthDataError(f"Dates between {EARLIEST_YEAR} and {LATEST_YEAR - 1} are supported.")
    return moment


@app.route("/api/sky")
def sky_endpoint():
    """The sky at a moment (default: now), with no birth chart: ?at=ISO."""
    try:
        moment = parse_moment(request.args.get("at"))
    except BirthDataError as failure:
        return error(str(failure))
    summary = transits.sky_summary(moment)
    sky = sky_at(moment)
    return jsonify({
        "at": moment.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "bodies": summary["bodies"],
        "aspects": sky["aspects"],
        "glossary": glossary(),
    })


def natal_transits(chart, moment, include_minor, owner_name=None, owner_key=None):
    current = transits.transits_at(moment, chart, include_minor)
    return {
        "transits": current["transits"],
        "house_positions": current["house_positions"],
        "house_lines": transit_house_lines(current["house_positions"], chart),
        "readings": transit_items(current["transits"], chart, owner_name, owner_key),
    }


@app.route("/api/transits", methods=["POST"])
def transits_endpoint():
    """Transits to one chart at a moment. Body: {person, at, include_minor_aspects}."""
    payload = request.get_json(silent=True) or {}
    try:
        moment = parse_moment(payload.get("at"))
        person = resolve_person(payload.get("person"))
        chart = build_natal(person)
    except BirthDataError as failure:
        return error(str(failure))
    except LookupError as failure:
        return error(str(failure), 404)
    result = natal_transits(chart, moment, bool(payload.get("include_minor_aspects")))
    return jsonify({
        "at": moment.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "natal": chart,
        "sky": transits.sky_summary(moment)["bodies"],
        **result,
        "intro": transit_content()["intro"],
        "framing": transit_content()["framing"],
        "glossary": glossary(),
        "degree_conventions": DEGREE_CONVENTIONS,
    })


@app.route("/api/transits/timeline", methods=["POST"])
def timeline_endpoint():
    """Transit timeline for one chart. Body: {person, start, end} (ISO; at most ~2 years)."""
    payload = request.get_json(silent=True) or {}
    try:
        start = parse_moment(payload.get("start"))
        end = parse_moment(payload.get("end")) if payload.get("end") else start + timedelta(days=365)
        person = resolve_person(payload.get("person"))
        chart = build_natal(person, readings=False)
        result = transits.timeline(chart, start, end, bool(payload.get("include_minor_aspects")))
    except BirthDataError as failure:
        return error(str(failure))
    except LookupError as failure:
        return error(str(failure), 404)
    except ValueError as failure:
        return error(str(failure))
    result["readings"] = {"timeline:" + item["id"]: timeline_reading(item, chart) for item in result["transits"]}
    return jsonify(result)


@app.route("/api/relationship-transits", methods=["POST"])
def relationship_transits_endpoint():
    """
    The current sky against two charts and their synastry.
    Body: {a, b, at, relationship_type}.
    """
    payload = request.get_json(silent=True) or {}
    try:
        moment = parse_moment(payload.get("at"))
        resolved_a = resolve_person(payload.get("a"))
        resolved_b = resolve_person(payload.get("b"))
        names = {"a": person_name(resolved_a, "Person A"), "b": person_name(resolved_b, "Person B")}
        chart_a = build_natal(resolved_a, who=names["a"])
        chart_b = build_natal(resolved_b, who=names["b"])
    except BirthDataError as failure:
        return error(str(failure))
    except LookupError as failure:
        return error(str(failure), 404)
    comparison = compare_charts(chart_a, chart_b)
    current_a = natal_transits(chart_a, moment, False, names["a"], "a")
    current_b = natal_transits(chart_b, moment, False, names["b"], "b")
    activations = transits.relationship_activations(current_a["transits"], current_b["transits"],
                                                    comparison["aspects"])
    return jsonify({
        "at": moment.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "names": names,
        "a": {"natal": chart_a, **current_a},
        "b": {"natal": chart_b, **current_b},
        "synastry_aspects": comparison["aspects"],
        "activations": activations,
        "relationship": relationship_transit_readings(activations, current_a["transits"], current_b["transits"],
                                                      names, chart_a, chart_b),
        "sky": transits.sky_summary(moment)["bodies"],
        "glossary": glossary(),
    })


def resolve_person(person):
    """
    A person is either birth data sent by the browser, or {"chart_id": ...}
    naming a chart in the signed-in user's own library. A chart id that
    isn't the signed-in user's is reported as not found, whoever owns it.
    """
    if isinstance(person, dict) and "chart_id" in person:
        saved = accounts.chart_payload(person["chart_id"])
        if saved is None:
            raise LookupError("Saved chart not found. Are you signed in to the right account?")
        return saved
    return person


# --------------------------------------------------------------------------
# Accounts (optional: guests never need them)
# --------------------------------------------------------------------------

app.config["PARSE_BIRTH"] = parse_birth
accounts.init_app(app, folder=os.environ.get("NATAL_INSTANCE"))

CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
    "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


@app.after_request
def security_headers(response):
    response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    if request.path.startswith("/api/"):
        # Birth data and account data must not sit in shared or disk caches.
        response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/house-systems")
def house_systems_endpoint():
    """Let the frontend ask which house systems exist, instead of hard-coding them."""
    return jsonify([
        {"key": key, "name": name}
        for key, (_code, name) in HOUSE_SYSTEMS.items()
    ])


if __name__ == "__main__":
    # debug=True reloads the server whenever you save a file, and shows
    # real error messages in the browser. Turn it off before deploying.
    app.run(debug=True, port=5000)
