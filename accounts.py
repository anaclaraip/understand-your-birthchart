"""
accounts.py — sign-in and the personal chart library, as a Flask blueprint.

Guests never touch this file: the rest of the app works without an account
and without storing anything.

Protections:
  * Passwords: scrypt hashes (werkzeug), at least 10 characters.
  * Sessions: a random token in an HttpOnly, SameSite=Strict cookie; only
    its hash is stored. Signing out deletes it server-side.
  * CSRF: every request that changes data must carry the header
    X-Natal-Request: 1. Browsers don't let other sites add custom headers
    without a CORS preflight, which this app never grants.
  * Sign-in attempts: at most 5 failures per username and per address every
    15 minutes.
  * Access: every chart and comparison query is filtered by the signed-in
    user's id, so ids belonging to someone else behave exactly like ids that
    don't exist (404), without revealing that they exist.
  * URLs: chart ids are random and no URL ever contains birth data.
"""

import re
import time
from collections import defaultdict, deque

from flask import Blueprint, current_app, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from storage import MAX_CHARTS, LimitReached, StorageError, Store

bp = Blueprint("accounts", __name__, url_prefix="/api/account")

COOKIE = "natal_session"
USERNAME = re.compile(r"^[a-z0-9_.-]{3,40}$")
MIN_PASSWORD, MAX_PASSWORD = 10, 200
ATTEMPTS, WINDOW_SECONDS = 5, 15 * 60
TIME_ACCURACY = ("exact", "approximate", "unknown")
RELATIONSHIP_TYPES = ("romantic", "friendship", "family", "professional", "general")

_failures = defaultdict(deque)


def store():
    return current_app.extensions["natal_store"]


def init_app(app, folder=None):
    app.extensions["natal_store"] = Store(folder) if folder else Store()
    app.register_blueprint(bp)

    @app.before_request
    def load_user():
        g.user_id = store().session_user(request.cookies.get(COOKIE))


def error(message, status=400):
    return jsonify({"error": message}), status


@bp.before_request
def protect():
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.headers.get("X-Natal-Request") != "1":
        return error("Missing request header.", 403)
    return None


def require_user():
    if not g.get("user_id"):
        return error("Please sign in first.", 401)
    return None


# --------------------------------------------------------------------------
# Rate limiting for sign-in
# --------------------------------------------------------------------------

def _too_many(keys):
    now = time.monotonic()
    for key in keys:
        attempts = _failures[key]
        while attempts and now - attempts[0] > WINDOW_SECONDS:
            attempts.popleft()
        if len(attempts) >= ATTEMPTS:
            return True
    return False


def _record_failure(keys):
    now = time.monotonic()
    for key in keys:
        _failures[key].append(now)


# --------------------------------------------------------------------------
# Account
# --------------------------------------------------------------------------

def _credentials():
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username") or "").strip().lower()
    password = payload.get("password")
    return username, password if isinstance(password, str) else ""


def _signed_in_response(user_id, status=200):
    token = store().create_session(user_id)
    response = jsonify(account_summary(user_id))
    response.status_code = status
    response.set_cookie(COOKIE, token, httponly=True, samesite="Strict", secure=request.is_secure,
                        max_age=30 * 24 * 3600, path="/")
    return response


def account_summary(user_id):
    user = store().user_by_id(user_id)
    return {"signed_in": True, "username": user["username"], "chart_count": store().count_charts(user_id),
            "chart_limit": MAX_CHARTS}


@bp.post("/register")
def register():
    username, password = _credentials()
    if not USERNAME.match(username):
        return error("Choose a username of 3–40 characters: letters, numbers, dots, dashes or underscores.")
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        return error(f"Choose a password of at least {MIN_PASSWORD} characters.")
    try:
        user_id = store().create_user(username, generate_password_hash(password))
    except StorageError as failure:
        return error(str(failure), 409)
    return _signed_in_response(user_id, 201)


@bp.post("/login")
def login():
    username, password = _credentials()
    keys = [f"user:{username}", f"addr:{request.remote_addr}"]
    if _too_many(keys):
        return error("Too many attempts. Please wait 15 minutes and try again.", 429)
    user = store().user_by_name(username)
    if not user or not check_password_hash(user["password_hash"], password):
        _record_failure(keys)
        return error("Username or password is incorrect.", 401)
    return _signed_in_response(user["id"])


@bp.post("/logout")
def logout():
    token = request.cookies.get(COOKIE)
    if token:
        store().end_session(token)
    response = jsonify({"signed_in": False})
    response.delete_cookie(COOKIE, path="/")
    return response


@bp.get("/me")
def me():
    if not g.get("user_id"):
        return jsonify({"signed_in": False, "chart_limit": MAX_CHARTS})
    return jsonify(account_summary(g.user_id))


@bp.delete("")
def delete_account():
    """Deletes the account and every chart and comparison in it. Needs the password."""
    problem = require_user()
    if problem:
        return problem
    payload = request.get_json(silent=True) or {}
    user = store().user_by_name(store().user_by_id(g.user_id)["username"])
    if not check_password_hash(user["password_hash"], str(payload.get("password") or "")):
        return error("Password is incorrect.", 403)
    store().delete_user(g.user_id)
    response = jsonify({"deleted": True, "signed_in": False})
    response.delete_cookie(COOKIE, path="/")
    return response


@bp.get("/export")
def export():
    """Everything stored for this account, as JSON (what is stored, shown plainly)."""
    problem = require_user()
    if problem:
        return problem
    user = store().user_by_id(g.user_id)
    return jsonify({"username": user["username"], "created_at": user["created_at"],
                    "charts": store().list_charts(g.user_id),
                    "comparisons": store().list_comparisons(g.user_id)})


# --------------------------------------------------------------------------
# Charts
# --------------------------------------------------------------------------

def clean_chart(payload, parse_birth):
    """
    Validate a chart for saving. Birth data goes through the same parser as
    every calculation, so nothing is stored that couldn't be calculated.
    """
    if not isinstance(payload, dict):
        raise ValueError("Send the chart as a JSON object.")
    name = " ".join(str(payload.get("name") or "").split())
    if not 1 <= len(name) <= 60:
        raise ValueError("Give the chart a name or nickname (up to 60 characters).")
    accuracy = payload.get("time_accuracy") or ("unknown" if payload.get("time_known") is False else "exact")
    if accuracy not in TIME_ACCURACY:
        raise ValueError("Birth time accuracy must be exact, approximate or unknown.")
    birth = dict(payload, time_known=accuracy != "unknown")
    arguments = parse_birth(birth)  # raises on anything invalid

    def text(field, limit):
        value = payload.get(field)
        return " ".join(str(value).split())[:limit] if isinstance(value, str) else ""

    return {
        "name": name,
        "date": arguments["date"],
        "time": arguments["time"],
        "time_known": arguments["time_known"],
        "time_accuracy": accuracy,
        "timezone": arguments["timezone"],
        "latitude": arguments["latitude"],
        "longitude": arguments["longitude"],
        "house_system": arguments["house_system"],
        "fold": arguments["fold"],
        "place": text("place", 200),
        "country": text("country", 100),
        "relationship_label": text("relationship_label", 40),
        "notes": str(payload.get("notes") or "")[:1000],
        "is_self": payload.get("is_self") is True,
    }


def _parse_birth():
    return current_app.config["PARSE_BIRTH"]


@bp.get("/charts")
def list_charts():
    problem = require_user()
    if problem:
        return problem
    charts = store().list_charts(g.user_id)
    query = (request.args.get("q") or "").strip().casefold()
    if query:
        charts = [c for c in charts if query in c["name"].casefold()
                  or query in c.get("relationship_label", "").casefold()]
    sort = request.args.get("sort") or "recent"
    if sort == "name":
        charts.sort(key=lambda c: c["name"].casefold())
    elif sort == "recent":
        charts.sort(key=lambda c: c["created_at"], reverse=True)
    else:
        return error("Sort by name or recent.")
    return jsonify({"charts": charts, "count": store().count_charts(g.user_id), "limit": MAX_CHARTS})


@bp.post("/charts")
def add_chart():
    problem = require_user()
    if problem:
        return problem
    try:
        data = clean_chart(request.get_json(silent=True), _parse_birth())
        chart_id = store().add_chart(g.user_id, data)
    except LimitReached as failure:
        return error(str(failure), 409)
    except ValueError as failure:
        return error(str(failure))
    return jsonify(store().get_chart(g.user_id, chart_id)), 201


@bp.get("/charts/<chart_id>")
def get_chart(chart_id):
    problem = require_user()
    if problem:
        return problem
    chart = store().get_chart(g.user_id, chart_id)
    return jsonify(chart) if chart else error("Chart not found.", 404)


@bp.put("/charts/<chart_id>")
def update_chart(chart_id):
    problem = require_user()
    if problem:
        return problem
    try:
        data = clean_chart(request.get_json(silent=True), _parse_birth())
    except ValueError as failure:
        return error(str(failure))
    if not store().update_chart(g.user_id, chart_id, data):
        return error("Chart not found.", 404)
    return jsonify(store().get_chart(g.user_id, chart_id))


@bp.delete("/charts/<chart_id>")
def delete_chart(chart_id):
    problem = require_user()
    if problem:
        return problem
    if not store().delete_chart(g.user_id, chart_id):
        return error("Chart not found.", 404)
    return jsonify({"deleted": True})


def chart_payload(chart_id):
    """Birth data of the signed-in user's chart, for calculations. None if not theirs."""
    if not g.get("user_id") or not isinstance(chart_id, str):
        return None
    return store().get_chart(g.user_id, chart_id)


# --------------------------------------------------------------------------
# Saved comparisons
# --------------------------------------------------------------------------

def _comparison_fields():
    payload = request.get_json(silent=True) or {}
    rtype = payload.get("relationship_type") or "general"
    if rtype not in RELATIONSHIP_TYPES:
        raise ValueError(f"Unknown relationship type: {rtype}")
    label = " ".join(str(payload.get("label") or "").split())[:80]
    return payload, rtype, label


@bp.get("/comparisons")
def list_comparisons():
    problem = require_user()
    if problem:
        return problem
    return jsonify({"comparisons": store().list_comparisons(g.user_id)})


@bp.post("/comparisons")
def add_comparison():
    problem = require_user()
    if problem:
        return problem
    try:
        payload, rtype, label = _comparison_fields()
    except ValueError as failure:
        return error(str(failure))
    comparison_id = store().add_comparison(g.user_id, str(payload.get("chart_a")), str(payload.get("chart_b")),
                                           rtype, label)
    if not comparison_id:
        return error("Both charts must be saved in your library.", 404)
    saved = next(c for c in store().list_comparisons(g.user_id) if c["id"] == comparison_id)
    return jsonify(saved), 201


@bp.put("/comparisons/<comparison_id>")
def update_comparison(comparison_id):
    problem = require_user()
    if problem:
        return problem
    try:
        _payload, rtype, label = _comparison_fields()
    except ValueError as failure:
        return error(str(failure))
    if not store().update_comparison(g.user_id, comparison_id, rtype, label):
        return error("Comparison not found.", 404)
    return jsonify({"updated": True})


@bp.delete("/comparisons/<comparison_id>")
def delete_comparison(comparison_id):
    problem = require_user()
    if problem:
        return problem
    if not store().delete_comparison(g.user_id, comparison_id):
        return error("Comparison not found.", 404)
    return jsonify({"deleted": True})
