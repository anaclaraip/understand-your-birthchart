"""
Accounts and the chart library: the 50-chart limit, editing, searching,
sorting, deleting, saved comparisons, access control between users,
encryption at rest and the CSRF header rule.

Each test gets a fresh, empty account database in a temporary folder.
"""

import sqlite3

import pytest

import accounts
import app as app_module
from storage import MAX_CHARTS, Store

HEADERS = {"X-Natal-Request": "1"}
BIRTH = {"date": "1995-06-15", "time": "14:30", "latitude": 49.1427, "longitude": 9.2109,
         "place": "Heilbronn, Germany", "country": "Germany", "time_accuracy": "exact"}


@pytest.fixture
def store(tmp_path, monkeypatch):
    fresh = Store(tmp_path)
    monkeypatch.setitem(app_module.app.extensions, "natal_store", fresh)
    accounts._failures.clear()
    return fresh


@pytest.fixture
def client(store):
    return app_module.app.test_client()


def register(client, username="alice", password="correct horse battery"):
    response = client.post("/api/account/register", json={"username": username, "password": password}, headers=HEADERS)
    assert response.status_code == 201, response.json
    return response


def add(client, name="Me", **extra):
    return client.post("/api/account/charts", json={**BIRTH, "name": name, **extra}, headers=HEADERS)


# --- guests ---------------------------------------------------------------------

def test_guest_can_use_everything_without_an_account(client, store):
    assert client.get("/api/account/me").json["signed_in"] is False
    assert client.post("/api/chart", json=BIRTH).status_code == 200
    assert client.post("/api/synastry", json={"a": BIRTH, "b": dict(BIRTH, date="1990-01-01")}).status_code == 200
    assert client.post("/api/transits", json={"person": BIRTH}).status_code == 200
    # Nothing about the guest was stored.
    with sqlite3.connect(store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM charts").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0


def test_guest_cannot_use_library(client):
    assert client.get("/api/account/charts").status_code == 401
    assert add(client).status_code == 401


# --- the library ------------------------------------------------------------------

def test_fifty_charts_and_not_one_more(client):
    register(client)
    for number in range(MAX_CHARTS):
        assert add(client, name=f"Person {number}").status_code == 201
    response = add(client, name="One too many")
    assert response.status_code == 409
    assert "50" in response.json["error"]
    assert client.get("/api/account/me").json["chart_count"] == MAX_CHARTS


def test_edit_search_sort_and_delete(client):
    register(client)
    ids = {}
    for name in ("Maria", "alex", "Daniel", "Best friend"):
        ids[name] = add(client, name=name, relationship_label="friend" if name == "Best friend" else "").json["id"]

    by_name = [c["name"] for c in client.get("/api/account/charts?sort=name").json["charts"]]
    assert by_name == ["alex", "Best friend", "Daniel", "Maria"]
    recent = [c["name"] for c in client.get("/api/account/charts?sort=recent").json["charts"]]
    assert recent == ["Best friend", "Daniel", "alex", "Maria"]
    assert [c["name"] for c in client.get("/api/account/charts?q=DAN").json["charts"]] == ["Daniel"]
    assert [c["name"] for c in client.get("/api/account/charts?q=friend").json["charts"]] == ["Best friend"]

    edited = client.put(f"/api/account/charts/{ids['alex']}", headers=HEADERS,
                        json={**BIRTH, "name": "Alex", "date": "1996-02-03", "notes": "met at uni"}).json
    assert edited["name"] == "Alex" and edited["date"] == "1996-02-03" and edited["notes"] == "met at uni"

    assert client.delete(f"/api/account/charts/{ids['Maria']}", headers=HEADERS).status_code == 200
    names = {c["name"] for c in client.get("/api/account/charts").json["charts"]}
    assert names == {"Alex", "Daniel", "Best friend"}


def test_saved_chart_keeps_all_required_fields(client):
    register(client)
    saved = add(client, name="Me", is_self=True, notes="my own", relationship_label="me",
                time_accuracy="approximate").json
    for field in ("name", "date", "time", "place", "country", "latitude", "longitude", "timezone",
                  "time_accuracy", "notes", "relationship_label", "is_self"):
        assert field in saved
    assert saved["timezone"] == "Europe/Berlin"
    assert saved["time_accuracy"] == "approximate" and saved["time_known"] is True
    unknown = add(client, name="Grandpa", time=None, time_accuracy="unknown").json
    assert unknown["time_known"] is False and unknown["time"] is None


def test_only_one_chart_is_marked_as_mine(client):
    register(client)
    first = add(client, name="Me", is_self=True).json["id"]
    add(client, name="Also me?", is_self=True)
    charts = client.get("/api/account/charts").json["charts"]
    assert [c["name"] for c in charts if c["is_self"]] == ["Also me?"]
    assert any(c["id"] == first and not c["is_self"] for c in charts)


def test_invalid_charts_are_rejected(client):
    register(client)
    assert add(client, name="").status_code == 400
    assert add(client, name="X", date="1995-02-30").status_code == 400
    assert add(client, name="X", latitude=123).status_code == 400


# --- reuse in synastry and transits, saved comparisons ---------------------------------

def test_saved_charts_are_reused_without_reentering(client):
    register(client)
    me = add(client, name="Me", is_self=True).json["id"]
    alex = add(client, name="Alex", date="1993-11-02", time="07:05", latitude=-23.55, longitude=-46.63).json["id"]
    data = client.post("/api/synastry", json={"a": {"chart_id": me}, "b": {"chart_id": alex},
                                              "relationship_type": "romantic"}).json
    assert data["names"] == {"a": "Me", "b": "Alex"}
    assert data["b"]["input"]["timezone"] == "America/Sao_Paulo"
    assert client.post("/api/transits", json={"person": {"chart_id": me}}).status_code == 200
    # The same chart in a second comparison, no duplication.
    maria = add(client, name="Maria", date="1990-05-05").json["id"]
    assert client.post("/api/synastry", json={"a": {"chart_id": me}, "b": {"chart_id": maria}}).status_code == 200
    assert client.get("/api/account/me").json["chart_count"] == 3


def test_saved_comparisons_keep_their_type_and_reference_charts(client, store):
    register(client)
    me = add(client, name="Me").json["id"]
    alex = add(client, name="Alex", date="1993-11-02").json["id"]
    saved = client.post("/api/account/comparisons", headers=HEADERS,
                        json={"chart_a": alex, "chart_b": me, "relationship_type": "romantic",
                              "label": "Alex + Me"}).json
    assert saved["relationship_type"] == "romantic"
    listed = client.get("/api/account/comparisons").json["comparisons"]
    assert listed == [saved]
    assert (saved["chart_a"], saved["chart_b"]) == (alex, me)
    # No birth data copied into the comparison row.
    with sqlite3.connect(store.path) as db:
        columns = [r[1] for r in db.execute("PRAGMA table_info(comparisons)")]
    assert not {"date", "time", "latitude"} & set(columns)
    client.put(f"/api/account/comparisons/{saved['id']}", headers=HEADERS,
               json={"relationship_type": "friendship", "label": "Alex + Me"})
    assert client.get("/api/account/comparisons").json["comparisons"][0]["relationship_type"] == "friendship"
    # Deleting a chart removes the comparisons that depend on it.
    client.delete(f"/api/account/charts/{alex}", headers=HEADERS)
    assert client.get("/api/account/comparisons").json["comparisons"] == []


# --- privacy and security ----------------------------------------------------------------

def test_users_cannot_reach_each_others_charts(store):
    alice, bob = app_module.app.test_client(), app_module.app.test_client()
    register(alice, "alice")
    register(bob, "bob")
    secret = add(alice, name="Alice's partner").json["id"]
    bob_chart = add(bob, name="Bob").json["id"]

    assert bob.get(f"/api/account/charts/{secret}").status_code == 404
    assert bob.put(f"/api/account/charts/{secret}", json={**BIRTH, "name": "hacked"}, headers=HEADERS).status_code == 404
    assert bob.delete(f"/api/account/charts/{secret}", headers=HEADERS).status_code == 404
    assert bob.post("/api/synastry", json={"a": {"chart_id": secret}, "b": BIRTH}).status_code == 404
    assert bob.post("/api/transits", json={"person": {"chart_id": secret}}).status_code == 404
    assert bob.post("/api/account/comparisons", headers=HEADERS,
                    json={"chart_a": secret, "chart_b": bob_chart}).status_code == 404
    assert all(c["name"] == "Bob" for c in bob.get("/api/account/charts").json["charts"])
    assert alice.get(f"/api/account/charts/{secret}").json["name"] == "Alice's partner"


def test_personal_data_is_encrypted_at_rest(client, store):
    register(client)
    add(client, name="Maria Secretname", notes="private note")
    raw = store.path.read_bytes()
    for plain in (b"Maria Secretname", b"private note", b"1995-06-15", b"Heilbronn", b"49.1427"):
        assert plain not in raw
    with sqlite3.connect(store.path) as db:
        password_hash = db.execute("SELECT password_hash FROM users").fetchone()[0]
    assert password_hash.startswith("scrypt:") and "correct horse" not in password_hash


def test_changes_need_the_csrf_header(client):
    response = client.post("/api/account/register", json={"username": "eve", "password": "x" * 12})
    assert response.status_code == 403
    register(client)
    assert client.post("/api/account/charts", json={**BIRTH, "name": "No header"}).status_code == 403


def test_session_cookie_flags(client):
    cookie = register(client).headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie


def test_login_logout_and_rate_limit(client):
    register(client)
    client.post("/api/account/logout", headers=HEADERS)
    assert client.get("/api/account/me").json["signed_in"] is False
    for _ in range(5):
        assert client.post("/api/account/login", json={"username": "alice", "password": "wrong password"},
                           headers=HEADERS).status_code == 401
    blocked = client.post("/api/account/login", json={"username": "alice", "password": "correct horse battery"},
                          headers=HEADERS)
    assert blocked.status_code == 429


def test_delete_account_removes_everything(client, store):
    register(client)
    me = add(client, name="Me").json["id"]
    other = add(client, name="Other").json["id"]
    client.post("/api/account/comparisons", headers=HEADERS, json={"chart_a": me, "chart_b": other})
    assert client.delete("/api/account", json={"password": "wrong"}, headers=HEADERS).status_code == 403
    assert client.delete("/api/account", json={"password": "correct horse battery"}, headers=HEADERS).status_code == 200
    with sqlite3.connect(store.path) as db:
        for table in ("users", "sessions", "charts", "comparisons"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    assert client.get("/api/account/me").json["signed_in"] is False


def test_birth_data_never_in_urls_and_api_not_cached(client):
    register(client)
    chart_id = add(client, name="Me").json["id"]
    assert "1995" not in chart_id and len(chart_id) >= 16
    response = client.get("/api/account/charts")
    assert response.headers["Cache-Control"] == "no-store"
    assert "Content-Security-Policy" in client.get("/").headers
