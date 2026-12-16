# Natal: an explorable birth chart

Enter a birth date, time and place. The app calculates where the Sun, Moon and
planets really were at that moment, draws the chart as an interactive sky, and
explains every part of it in plain language. Each explanation follows the same
steps: what the planet means, its sign, its house, what the three mean together,
and everyday examples.

Positions are real astronomy (Swiss Ephemeris). Meanings are astrological
tradition, presented as a framework for self-reflection, not as science or
prediction.

Beyond the birth chart, the site has six sections, linked from the top bar:

| Section | What it does |
|---|---|
| My Birth Chart | The interactive natal chart (above), now with exact degrees, minutes and seconds |
| Synastry | Two charts on one double wheel (A inside, B outside), inter-chart aspects, house overlays both ways, degree connections, and an overview read through a relationship type (romantic, friendship, family, professional, general). Changing the type changes only the words, never the calculation |
| Degree Analysis | Each point's exact degree, degree theory, critical/anaretic/early/late degrees, decan and Sabian degree number, with every convention stated |
| Current Transits | The sky at any moment against a chart: aspects with orb, applying/separating, retrograde, period of influence; a timeline with exact hits and retrograde passes; stations and ingresses |
| Relationship Transits | Transits to each person, transits that activate a synastry contact, and cautious shared themes, each marked as touching one chart, both, or the contact |
| My Saved Charts | People entered this session, an optional on-device list, and an optional account (up to 50 charts, saved comparisons) |

The design and its reasoning are in [docs/EXPANSION_PLAN.md](docs/EXPANSION_PLAN.md).

## Privacy and stored data

- **Guests:** nothing is stored. People entered stay in the page's memory and
  are gone when the tab closes. Birth data travels only in POST bodies, never
  in URLs, so it doesn't reach browser history, access logs or referrers.
- **On this device** (opt-in): the browser's `localStorage`. It is lost if
  browser data is cleared, and the page says so.
- **Account** (opt-in): `instance/accounts.sqlite`. Passwords are scrypt
  hashes; each saved chart is encrypted (Fernet) with the key in
  `instance/storage.key`. Every query is scoped to the signed-in user, so one
  account can't read another's charts. Sessions use an HttpOnly, SameSite=Strict
  cookie; changes also need a custom header (CSRF). Sign-in is rate-limited.
  Users can delete a chart, download all their data, or delete their account
  and everything in it.
- **Back up `instance/storage.key`** together with the database. Without the
  key the saved charts can't be decrypted. Never commit `instance/` (it is in
  `.gitignore`).
- The server keeps a small in-memory cache of recent calculations to stay
  fast. It is never written to disk and clears on restart.

## Run it (Windows)

**Double-click `start.bat`.** The first time, it sets everything up (a minute
or two). Then it starts the app and opens http://127.0.0.1:5000 in your browser.
Keep its window open while you use the site; close it to stop.

Opening `static/index.html` directly does **not** work: the page needs the app
behind it for city search and calculations, and it will tell you so.

By hand, the same thing is:

```powershell
cd understand-your-birthchart
python -m venv .venv                                   # first time only
.venv\Scripts\python -m pip install -r requirements.txt # first time only
.venv\Scripts\python tools\build_places_db.py          # first time only: the city atlas
.venv\Scripts\python app.py
```

## The city atlas

Like Astro-Seek, the app keeps its own database of places, `data/places.sqlite`:
every place in the world with 500 or more inhabitants (about 240,000), with
coordinates, region and country, from [GeoNames](https://www.geonames.org)
(CC BY 4.0). It's searchable by any Latin-script name, so Lisboa, München,
Sao Paulo and Nueva York all work, and it needs no internet connection.
Rebuild it with `tools/build_places_db.py` to pick up GeoNames updates.

The time zone is then found from the coordinates (`timezonefinder`), and the
offset in force on the birth date, including historical daylight saving, comes
from the IANA time-zone database (`tzdata`).

If a place isn't in the atlas (a hamlet under 500 people), the app asks the free
Open-Meteo and Photon geocoders online. Failing that, coordinates can be typed
under **Advanced**.

## Tests

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest              # everything
.venv\Scripts\python -m pytest -m "not e2e and not live"   # fast, offline
```

| File | What it checks |
|---|---|
| `tests/test_chart.py` | Positions against published events (1999 eclipse, equinox and solstice moments, a Mercury retrograde, Pluto's Scorpio dates), the Ascendant against the textbook formula, historical daylight saving, impossible and repeated clock times, polar latitudes, unknown birth time |
| `tests/test_interpretations.py` | Every point × sign × house reading fills completely; 60 random charts produce readings that match their own data |
| `tests/test_atlas.py` | The local atlas: small towns, accents, other-language names, City, Country |
| `tests/test_api_and_places.py` | Input validation, error messages, online place-search fallbacks (geocoders faked) |
| `tests/test_live_geocoding.py` | Real cities against the real geocoders (`-m live`; skipped offline) |
| `tests/test_degrees.py` | Degree formatting (truncated, never rounded), degree theory, critical/anaretic degrees, decans, Sabian numbering, degree-aware readings |
| `tests/test_synastry.py` | Inter-aspects against hand-checked longitudes, orbs, house overlays both ways and with unknown times, degree connections, relationship type changing words only |
| `tests/test_transits.py` | Transit positions, applying/separating, exact-hit dates, retrograde passes, stations, ingresses, relationship activations, the per-thread ephemeris regression |
| `tests/test_accounts.py` | Registration, sign-in, rate limit, CSRF header, 50-chart limit, one user unable to see another's charts, encryption at rest, account deletion |
| `tests/test_e2e_browser.py` | A real browser (Edge/Chrome): the whole journey, every planet, aspect, sign and house clickable, wheel positions matching the data, phone/tablet/desktop layouts, synastry and the type switch, transits, guest data not persisted, account library (`-m e2e`) |

## How the pieces fit

```
browser ──▶ app.py ──┬─▶ places.py ──▶ data/places.sqlite    (city atlas; online fallback)
                     │             └─▶ timezonefinder         (coordinates → time zone, offline)
                     ├─▶ chart.py ────▶ Swiss Ephemeris        (all the maths)
                     │   ├─ degrees.py / synastry.py / transits.py   (more maths, built on chart.py)
                     ├─▶ interpretations/ ─▶ content/*.json    (all the words)
                     └─▶ accounts.py ─▶ storage.py ─▶ instance/ (optional saved charts)
```

| Part | Responsibility | Never does |
|---|---|---|
| `chart.py` | Positions, houses, aspects, time zones, DST edge cases | Words, web |
| `places.py` | Place search with caching and a fallback provider; time zone from coordinates | Maths |
| `interpretations/engine.py` | Builds readings by combining chart data with content | Calculates positions |
| `interpretations/content/` | All explanatory text, as JSON | — |
| `degrees.py`, `synastry.py`, `transits.py` | Degree techniques, chart comparison, transits and timelines | Words, web |
| `interpretations/*_readings.py` | Degree, synastry and transit readings from content | Calculates positions |
| `storage.py`, `accounts.py` | Encrypted saved charts, sessions, per-user access | Astrology |
| `app.py` | Validation and JSON endpoints | Logic |
| `static/js/*.js`, `static/js/views/` | Form, wheels, panels, one module per section | Astrology or interpretation text |

### API

- `GET /api/places?q=recife`: matching places with region, country, coordinates and IANA time zone. A 503 means the search is down, and the form switches to manual coordinates.
- `POST /api/timezone`: `{latitude, longitude, date, time, fold}`. Returns the zone, the UTC offset in force that day, whether daylight saving applied, and whether the clock time was `ok`, `nonexistent` or `ambiguous`. GET with the same query parameters still works for scripts; the page uses POST to keep birth data out of URLs.
- `POST /api/chart`: `{date, time, latitude, longitude}` plus optional `time_known`, `timezone`, `house_system`, `fold`, `place`. Returns the chart, its `readings` and the `glossary`.
- `GET /api/relationship-types`; `POST /api/synastry` `{a, b, relationship_type, include_minor_aspects}`.
- `GET /api/sky?at=ISO`; `POST /api/transits`, `/api/transits/timeline`, `/api/relationship-transits`.
- `/api/account/...`: register, login, logout, me, export, delete account, charts and comparisons (CRUD). A person can be sent as birth data or as `{chart_id}` of a chart the signed-in user owns.

### Adding or editing interpretations

All text lives in `interpretations/content/`:

- `points.json`: what each planet/point represents, its role in aspects, and the template that combines sign + house
- `signs.json`, `houses.json`, `aspects.json`, `pairs.json`, `elements.json`, `glossary.json`
- `degrees.json`, `synastry.json`, `relationship_types.json`, `transits.json`: the texts for the new sections
- `placements_*.json`: a hand-written paragraph and an everyday example for each point in each sign

Write `[[term]]` to link a glossary entry. `pytest` fails if a template has a
gap, a glossary term is missing, or a point/sign combination has no text.

## Accuracy notes

- Planets: Swiss Ephemeris Moshier mode, about 1 arcsecond 1800–2100. Dates outside 1800–2100 are refused.
- Chiron: `ephe/seas_18.se1` (Swiss Ephemeris asteroid file, 1800–2399).
- Time zones: IANA database via `tzdata`, including historical rule changes.
- Placidus and Koch houses can't be drawn inside the polar circles. There the
  chart falls back to Porphyry and says so.
- Without a birth time, the chart uses noon, hides houses and angles, and marks
  anything that changes across the day (often the Moon's sign) as uncertain.

## Licence

- **Code:** [GNU AGPL-3.0](LICENSE). The chart calculations use the
  [Swiss Ephemeris](https://www.astro.com/swisseph/), which is dual-licensed
  (AGPL or commercial); this project uses it under the AGPL. If you run a
  modified version of this app for other people, you must offer them its
  source code.
- **Interpretation texts** (`interpretations/content/*.json`):
  [CC BY-NC-SA 4.0](interpretations/content/LICENSE.md). Free to share and
  adapt for non-commercial use, with credit; ask for commercial use.
- **City data:** [GeoNames](https://www.geonames.org), CC BY 4.0.
