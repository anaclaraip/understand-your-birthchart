"""
app.py — the web layer.

Deliberately thin. Its only jobs are: serve the page, accept a request,
validate it, hand the numbers to chart.py, and send JSON back. All the
real logic lives in chart.py.

This is the pattern almost every web app follows, and it is worth
internalising early: the transport layer should be boring.
"""

from flask import Flask, jsonify, request, send_from_directory

from chart import HOUSE_SYSTEMS, calculate_chart

app = Flask(__name__, static_folder="static", static_url_path="")


@app.route("/")
def index():
    """Serve the single HTML page. Everything else happens over the API."""
    return send_from_directory("static", "index.html")


@app.route("/api/chart", methods=["POST"])
def chart_endpoint():
    """
    Accept birth data as JSON, return a full chart as JSON.

    Keeping this as an API — rather than rendering HTML on the server —
    means the same endpoint could later feed a mobile app, or a Java
    client, without any changes.
    """
    payload = request.get_json(silent=True) or {}

    # Never trust what arrives from the browser. Check it before using it.
    required = ["date", "time", "timezone", "latitude", "longitude"]
    missing = [field for field in required if not payload.get(field)]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    try:
        latitude = float(payload["latitude"])
        longitude = float(payload["longitude"])
    except (TypeError, ValueError):
        return jsonify({"error": "Latitude and longitude must be numbers."}), 400

    if not -90 <= latitude <= 90:
        return jsonify({"error": "Latitude must be between -90 and 90."}), 400
    if not -180 <= longitude <= 180:
        return jsonify({"error": "Longitude must be between -180 and 180."}), 400

    house_system = payload.get("house_system", "placidus")
    if house_system not in HOUSE_SYSTEMS:
        return jsonify({"error": f"Unknown house system: {house_system}"}), 400

    try:
        result = calculate_chart(
            date=payload["date"],
            time=payload["time"],
            timezone=payload["timezone"],
            latitude=latitude,
            longitude=longitude,
            house_system=house_system,
            include_minor_aspects=bool(payload.get("include_minor_aspects", True)),
        )
    except Exception as error:
        # A bad timezone name or malformed date lands here. Report it back
        # rather than letting Flask return a bare 500 page.
        return jsonify({"error": f"Could not calculate chart: {error}"}), 400

    return jsonify(result)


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
