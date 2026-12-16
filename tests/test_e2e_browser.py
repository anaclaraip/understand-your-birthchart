"""
End-to-end tests in a real browser (Microsoft Edge or Chrome via Playwright).

They start the real Flask app on a spare port, drive the page like a user,
and compare what the page shows with what the API calculated. Place search
is replaced by a fixed list so the tests run offline and repeatably.

Skipped automatically if no supported browser is installed.
Run only these with:  pytest -m e2e
"""

import math
import threading

import pytest
from werkzeug.serving import make_server

import app as app_module
import places

pytestmark = pytest.mark.e2e
playwright_api = pytest.importorskip("playwright.sync_api")

FAKE_PLACES = {
    "recife": [{"name": "Recife", "region": "Pernambuco", "country": "Brazil", "country_code": "BR",
                "latitude": -8.0539, "longitude": -34.8811, "population": 1, "source": "test"}],
    "berlin": [{"name": "Berlin", "region": "State of Berlin", "country": "Germany", "country_code": "DE",
                "latitude": 52.5244, "longitude": 13.4105, "population": 1, "source": "test"}],
}


@pytest.fixture(scope="module")
def server():
    original = places._search_open_meteo
    places._search_open_meteo = lambda name, limit: [dict(p) for p in FAKE_PLACES.get(name.lower()[:6], [])]
    places._search_photon = lambda name, limit: []
    places._cache.clear()
    http = make_server("127.0.0.1", 0, app_module.app, threaded=True)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{http.server_port}"
    http.shutdown()
    places._search_open_meteo = original


@pytest.fixture(scope="module")
def browser():
    with playwright_api.sync_playwright() as p:
        launched = None
        for channel in ("msedge", "chrome", None):
            try:
                launched = p.chromium.launch(channel=channel) if channel else p.chromium.launch()
                break
            except Exception:
                continue
        if launched is None:
            pytest.skip("no Chromium-based browser available")
        yield launched
        launched.close()


@pytest.fixture
def page(browser, server):
    context = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    page = context.new_page()
    page.errors = []
    page.on("pageerror", lambda error: page.errors.append(str(error)))
    page.on("console", lambda m: page.errors.append(m.text) if m.type == "error" else None)
    page.goto(server)
    yield page
    assert page.errors == [], page.errors
    context.close()


def fill_birth(page, date="1987-03-03", time="08:15", city="Recife"):
    page.fill("#date", date)
    if time is None:
        page.check("#time-unknown")
    else:
        page.fill("#time", time)
    page.click("#place")
    page.keyboard.type(city)
    page.wait_for_selector("#place-list li")
    page.keyboard.press("Enter")
    page.wait_for_selector("#place-confirm:not([hidden])")


def reveal(page):
    with page.expect_response("**/api/chart") as response_info:
        page.click("#reveal")
    data = response_info.value.json()
    page.wait_for_selector("#universe:not([hidden])")
    page.wait_for_selector("#wheel .planet")
    return data


def panel_title(page):
    return page.inner_text("#panel .reading-title").replace("︎", "").strip()


# --------------------------------------------------------------------------
# The full journey
# --------------------------------------------------------------------------

def test_city_search_shows_historical_time_zone(page):
    fill_birth(page)
    text = page.inner_text("#place-confirm")
    assert "Recife, Pernambuco, Brazil" in text
    assert "America/Recife" in text
    assert "UTC−3 on 3 March 1987" in text


def test_every_point_on_the_wheel_opens_its_own_reading(page):
    fill_birth(page)
    chart = reveal(page)
    for point in chart["bodies"] + chart["angles"]:
        page.click(f"#wheel .planet[data-id='{point['id']}']", force=True)
        expected = chart["readings"]["items"][point["id"]]["title"]
        assert panel_title(page).endswith(expected), (point["id"], panel_title(page))
        assert point["sign"] in expected
        subtitle = page.inner_text("#panel .reading-subtitle")
        assert point["formatted"] in subtitle
        # six steps: represents, sign, house, exact degree, combined, everyday
        assert page.locator("#panel .step").count() == 6


def test_wheel_positions_match_calculated_longitudes(page):
    fill_birth(page)
    chart = reveal(page)
    asc = next(a["longitude"] for a in chart["angles"] if a["id"] == "ascendant")
    dots = page.eval_on_selector_all(
        "#wheel .planet .planet-dot",
        "nodes => nodes.map(n => ({id: n.closest('.planet').dataset.id, x: +n.getAttribute('cx'), y: +n.getAttribute('cy')}))")
    assert len(dots) == len(chart["bodies"])
    for dot in dots:
        body = next(b for b in chart["bodies"] if b["id"] == dot["id"])
        drawn = math.degrees(math.atan2(500 - dot["y"], dot["x"] - 500))
        expected = (180 + body["longitude"] - asc) % 360
        difference = abs((drawn - expected + 180) % 360 - 180)
        assert difference < 0.05, (dot["id"], drawn, expected)


def test_every_aspect_sign_and_house_is_explorable(page):
    fill_birth(page)
    chart = reveal(page)
    for aspect in chart["aspects"]:
        page.dispatch_event(f"#wheel .aspect[data-id='{aspect['id']}']", "click")
        text = page.inner_text("#panel")
        assert f"{aspect['orb']}°" in text
        assert aspect["from"] in text and aspect["to"] in text
    for sign in ["Aries", "Leo", "Pisces"]:
        page.click(f"#wheel .sign-segment[data-id='sign_{sign}']", force=True)
        assert panel_title(page) == sign
    for house in chart["houses"]:
        page.dispatch_event(f"#wheel .house-segment[data-id='{house['id']}']", "click")
        assert panel_title(page).startswith(f"{house['number']}")
        assert house["formatted"] in page.inner_text("#panel")


def test_relating_two_planets(page):
    fill_birth(page)
    chart = reveal(page)
    page.click("#dock .chip[data-id='venus']")
    page.click("#panel .chip:has-text('Saturn')")
    key = "saturn__venus"
    pair = chart["readings"]["pairs"][key]
    if pair["aspect_id"]:
        aspect = next(a for a in chart["aspects"] if a["id"] == pair["aspect_id"])
        assert f"{aspect['orb']}°" in page.inner_text("#panel")
    else:
        assert f"{chart['separations'][key]}° apart" in page.inner_text("#panel")
    # Both planets stay lit on the wheel.
    assert page.locator("#wheel .planet.is-related[data-id='venus']").count() == 1
    assert page.locator("#wheel .planet.is-related[data-id='saturn']").count() == 1
    page.click("#panel .panel-nav >> text=Back")
    assert panel_title(page).endswith(chart["readings"]["items"]["venus"]["title"])


def test_steps_open_progressively_and_glossary_explains_terms(page):
    fill_birth(page)
    reveal(page)
    page.click("#dock .chip[data-id='moon']")
    assert page.locator("#panel .step[open]").count() == 1
    page.click("#panel .step-next >> nth=0")
    assert page.locator("#panel .step[open]").count() == 1
    assert page.locator("#panel .step >> nth=1").get_attribute("open") is not None
    page.click("#panel .step >> nth=3 >> summary")
    term = page.locator("#panel .step[open] .term").first
    term.hover()
    assert page.locator("#term-tip").is_visible()


def test_numbers_dialog_shows_the_working(page):
    fill_birth(page)
    chart = reveal(page)
    page.click("#open-numbers")
    text = page.inner_text("#numbers")
    assert chart["computation"]["utc"] in text
    assert str(chart["computation"]["julian_day"]) in text


def test_keyboard_only_selection(page):
    fill_birth(page)
    chart = reveal(page)
    page.focus("#wheel .planet[data-id='sun']")
    page.keyboard.press("Enter")
    assert panel_title(page).endswith(chart["readings"]["items"]["sun"]["title"])
    page.keyboard.press("Escape")
    assert panel_title(page) == "Welcome to your sky"


# --------------------------------------------------------------------------
# Edge cases
# --------------------------------------------------------------------------

def test_unknown_birth_time(page):
    fill_birth(page, time=None)
    chart = reveal(page)
    assert page.locator("#wheel .house-segment").count() == 0
    assert "houses and angles hidden" in page.text_content("#wheel")
    assert "Without a birth time" in page.inner_text("#notes")
    page.click("#dock .chip[data-id='mars']")
    assert "The house: unknown" in page.inner_text("#panel")
    assert chart["angles"] == []


def test_daylight_saving_gap_and_repeat_are_explained(page):
    fill_birth(page, date="2023-03-26", time="02:30", city="Berlin")
    assert "didn't exist on that date" in page.inner_text("#place-confirm")
    reveal(page)
    assert "did not exist" in page.inner_text("#notes")

    page.click("#new-chart")
    page.fill("#date", "2023-10-29")
    page.fill("#time", "02:30")
    page.dispatch_event("#time", "change")
    page.wait_for_selector("#fold-choice:not([hidden])")
    page.check("#fold-choice input[value='1']")
    chart = reveal(page)
    assert chart["computation"]["utc"] == "2023-10-29 01:30 UTC"


def test_search_outage_falls_back_to_coordinates(page):
    page.route("**/api/places*", lambda route: route.fulfill(
        status=503, content_type="application/json",
        body='{"error": "Place search is unavailable right now.", "fallback": "manual"}'))
    page.fill("#date", "1995-06-15")
    page.fill("#time", "14:30")
    page.click("#place")
    page.keyboard.type("Heilbronn")
    page.wait_for_selector("#advanced[open]")
    assert "enter coordinates" in page.inner_text("#place-status")
    # The browser logs the deliberate 503; that's expected here, not a page error.
    page.errors[:] = [e for e in page.errors if "503" not in e]
    page.fill("#latitude", "49.1427")
    page.fill("#longitude", "9.2109")
    page.wait_for_selector("#place-confirm:not([hidden])")
    assert "Europe/Berlin" in page.inner_text("#place-confirm")
    chart = reveal(page)
    assert chart["computation"]["utc"] == "1995-06-15 12:30 UTC"


def test_form_validation_messages(page):
    page.click("#reveal")
    assert "date of birth" in page.inner_text("#form-error")
    page.fill("#date", "1995-06-15")
    page.click("#reveal")
    assert "birth time" in page.inner_text("#form-error")
    page.fill("#time", "14:30")
    page.fill("#place", "Somewhere")
    page.click("#reveal")
    assert "choose the birthplace" in page.inner_text("#form-error")


@pytest.mark.parametrize("width,height", [(390, 844), (768, 1024), (1280, 800)])
def test_layout_fits_screen_sizes(browser, server, width, height):
    context = browser.new_context(viewport={"width": width, "height": height}, reduced_motion="reduce")
    page = context.new_page()
    page.goto(server)
    fill_birth(page)
    reveal(page)
    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 0, f"horizontal overflow of {overflow}px at {width}px"
    wheel = page.locator("#wheel").bounding_box()
    assert wheel["width"] > min(width, 640) * 0.8
    page.click("#dock .chip[data-id='moon']")
    assert page.locator("#panel .reading-title").is_visible()
    context.close()


# ---- The expanded journey: synastry, degrees, transits, library -------------

def fill_person(page, prefix, name, date, time, city):
    page.fill(f"#{prefix}name", name)
    page.fill(f"#{prefix}date", date)
    page.fill(f"#{prefix}time", time)
    page.click(f"#{prefix}place")
    page.keyboard.type(city)
    page.wait_for_selector(f"#{prefix}place-list li")
    page.keyboard.press("Enter")
    page.wait_for_selector(f"#{prefix}place-confirm:not([hidden])")


def two_people_in_synastry(page):
    fill_person(page, "", "Me", "1987-03-03", "08:15", "Recife")
    page.click("#reveal")
    page.wait_for_selector("#wheel .planet")
    page.click("#site-nav a[data-route='synastry']")
    page.wait_for_selector("#syn-a")
    me = page.eval_on_selector("#syn-a", "s => [...s.options].find(o => o.text.includes('Me')).value")
    page.select_option("#syn-a", me)
    page.select_option("#syn-b", "__add__")
    page.wait_for_selector("#person-dialog[open]")
    fill_person(page, "pd-", "Alex", "1990-08-17", "22:40", "Berlin")
    page.click("#pd-reveal")
    page.wait_for_selector("#person-dialog", state="hidden")


def test_synastry_journey_and_type_switch_keeps_calculation(page):
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    two_people_in_synastry(page)
    page.click("#syn-types label:has(input[value='romantic'])")
    page.click("#syn-go")
    page.wait_for_selector("#syn-wheel .aspect--inter")
    assert page.locator("#syn-wheel .planet--inner").count() > 0
    assert page.locator("#syn-wheel .planet--outer").count() > 0

    first = page.eval_on_selector("#syn-wheel .aspect--inter", "n => n.dataset.id")
    page.dispatch_event(f"#syn-wheel .aspect--inter[data-id='{first}']", "click")
    text = page.inner_text("#syn-panel")
    for name in ("Me", "Alex"):
        assert name in text
    assert "orb" in text.lower()
    title_before = page.inner_text("#syn-panel .reading-title")

    state = "window.__natal.views.synastry.state().result"
    before = page.evaluate(f"JSON.stringify({state}.synastry)")
    page.click("#syn-types label:has(input[value='professional'])")
    page.wait_for_function(f"() => {state}.readings.relationship_type === 'professional'")
    assert page.evaluate(f"JSON.stringify({state}.synastry)") == before
    # the same contact stays open after the switch
    assert page.inner_text("#syn-panel .reading-title") == title_before

    # birth data never goes into a URL (hash or query)
    assert "1987" not in page.url and "1990" not in page.url
    assert not [u for u in requests if "1987-03-03" in u or "1990-08-17" in u]


def test_guest_data_is_not_persisted(page):
    fill_person(page, "", "Me", "1987-03-03", "08:15", "Recife")
    page.click("#reveal")
    page.wait_for_selector("#wheel .planet")
    stored = page.evaluate("JSON.stringify([Object.entries(localStorage), Object.entries(sessionStorage)])")
    assert "1987" not in stored
    assert page.context.cookies() == []


def test_degrees_and_transits_views(page):
    fill_person(page, "", "Me", "1987-03-03", "08:15", "Recife")
    page.click("#reveal")
    page.wait_for_selector("#wheel .planet")

    page.click("#site-nav a[data-route='degrees']")
    page.wait_for_selector("#dg-table .degree-row")
    assert "°" in page.inner_text("#dg-table")

    page.click("#site-nav a[data-route='transits']")
    page.click("#tr-go")
    page.wait_for_selector("#tr-wheel .planet--outer")
    # planet bodies use per-wheel gradients; a duplicate id would leave them unfilled
    fills = page.eval_on_selector_all("#tr-wheel .planet--outer circle[fill^='url']",
                                      "ns => ns.map(n => n.getAttribute('fill'))")
    assert fills and all(f.startswith("url(#tr-wheel") for f in fills), fills[:3]
    page.wait_for_selector("#tl-body .timeline-row", timeout=20000)
    page.click("#tl-body .timeline-row >> nth=0")
    assert "exact" in page.inner_text("#tr-panel").lower()


def test_account_library_saves_charts(page):
    fill_person(page, "", "Me", "1987-03-03", "08:15", "Recife")
    page.click("#reveal")
    page.wait_for_selector("#wheel .planet")
    page.click("#site-nav a[data-route='library']")
    page.fill("#acc-register-user", "e2e-user")
    page.fill("#acc-register-pass", "a long password")
    page.click("#acc-register-pass >> xpath=ancestor::form >> button[type=submit]")
    page.wait_for_selector("text=Signed in as e2e-user")
    page.click(".lib-row >> text=Save to account")
    page.wait_for_selector(".lib-row:has-text('Account')")
    cookies = {c["name"]: c for c in page.context.cookies()}
    assert any(c["httpOnly"] for c in cookies.values())
