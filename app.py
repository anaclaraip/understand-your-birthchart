"""
app.py — the web layer.

Deliberately thin. Its only jobs are: serve the page, accept a request,
validate it, hand the numbers to the modules that do the work, and send JSON
back.

    chart.py           astronomy and astrology maths   (no web, no words)
    places.py          place search and time zones     (no maths)
    interpretations/   words, built from chart data    (no maths)
"""

import re
from datetime import date as Date

from flask import Flask, jsonify, request, send_from_directory

from chart import HOUSE_SYSTEMS, ChartInputError, calculate_chart, describe_offset, resolve_local_time
from interpretations import build_readings, glossary
from places import PlaceSearchError, search_places, timezone_for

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


@app.route("/api/timezone")
def timezone_endpoint():
    """
    Which clock was in use at this place on this date and time?
    ?latitude=..&longitude=..&date=YYYY-MM-DD&time=HH:MM

    Lets the form confirm the offset (and warn about daylight-saving gaps)
    before the chart is calculated.
    """
    latitude, longitude, problem = parse_coordinates(request.args)
    if problem:
        return error(problem)
    zone = timezone_for(latitude, longitude)
    result = {"timezone": zone}

    date_value = request.args.get("date")
    if date_value and not validate_date(date_value):
        time_value = request.args.get("time") or "12:00"
        if not TIME_PATTERN.match(time_value):
            return error("Please enter a time as HH:MM.")
        try:
            fold = 1 if request.args.get("fold") == "1" else 0
            local, status = resolve_local_time(date_value, time_value, zone, fold)
        except ChartInputError as failure:
            return error(str(failure))
        result.update(describe_offset(local), time_status=status)
    return jsonify(result)


@app.route("/api/chart", methods=["POST"])
def chart_endpoint():
    """
    Accept birth data as JSON, return the chart plus its readings as JSON.

    Required: date, latitude, longitude, and time unless time_known is false.
    Optional: timezone (otherwise found from the coordinates), house_system,
    fold (0 or 1, for clock times that happened twice), place (a label).
    """
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return error("Send the birth data as a JSON object.")

    # Never trust what arrives from the browser. Check it before using it.
    # Note `is None` rather than falsiness: latitude 0 is a real place.
    time_known = payload.get("time_known", True) is not False
    required = ["date", "latitude", "longitude"] + (["time"] if time_known else [])
    missing = [field for field in required if payload.get(field) in (None, "")]
    if missing:
        return error(f"Missing fields: {', '.join(missing)}")

    problem = validate_date(payload["date"])
    if problem:
        return error(problem)
    if time_known and not TIME_PATTERN.match(str(payload["time"])):
        return error("Please enter a time as HH:MM.")

    latitude, longitude, problem = parse_coordinates(payload)
    if problem:
        return error(problem)

    house_system = payload.get("house_system") or "placidus"
    if house_system not in HOUSE_SYSTEMS:
        return error(f"Unknown house system: {house_system}")

    timezone = payload.get("timezone") or timezone_for(latitude, longitude)

    try:
        chart = calculate_chart(
            date=payload["date"],
            time=payload.get("time") if time_known else None,
            timezone=timezone,
            latitude=latitude,
            longitude=longitude,
            house_system=house_system,
            include_minor_aspects=bool(payload.get("include_minor_aspects", False)),
            time_known=time_known,
            fold=1 if payload.get("fold") in (1, "1") else 0,
        )
    except ChartInputError as failure:
        return error(str(failure))

    if isinstance(payload.get("place"), str):
        chart["input"]["place"] = payload["place"][:200]

    chart["readings"] = build_readings(chart)
    chart["glossary"] = glossary()
    return jsonify(chart)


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
