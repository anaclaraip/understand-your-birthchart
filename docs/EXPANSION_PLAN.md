# Expansion plan: synastry, degrees, transits, chart library

Written December 2026, after an audit of the code as it stood (177 tests passing).

## What exists and is kept

| Layer | File | Kept as is | Extended |
|---|---|---|---|
| Astronomy | `chart.py` | ephemeris, time zones, DST handling, houses, unknown-time logic | exact degrees (arcseconds), a general aspect finder usable between two charts, positions for any UTC moment |
| Words | `interpretations/engine.py` + `content/*.json` | point/sign/house/aspect readings | degree layer, synastry readings, transit readings, each in its own module |
| Web | `app.py` | existing endpoints unchanged | new endpoints per feature, an account blueprint |
| UI | `static/js/*` | wheel, panel, glossary, starfield | bi-wheel (shared by synastry and transits), navigation between views, reusable birth form |

The rule from the first build stays: **calculation, content and UI are separate.**
New astronomy goes in Python calculation modules, new words go in JSON content,
and the JS only draws and lays things out.

## Problems found in the audit

1. `split_position` gives degrees and minutes only; longitudes are rounded to
   4 decimals. Arcseconds, and an unrounded longitude, are needed for degree work.
2. `find_aspect` / `calculate_aspects` only handle points in one chart.
3. `form.js` uses fixed element ids, so it cannot be on the page twice
   (synastry needs two people).
4. **Privacy:** `form.js` saves the last birth data in `localStorage`
   automatically. Guests must not have data stored unless they choose to, so
   this becomes opt-in.

## New modules

- `chart.py`: exact position fields, `cross_aspects(points_a, points_b, orbs)`,
  `sky_at(utc_datetime)`.
- `synastry.py`: inter-chart aspects, house overlays (each direction), degree
  connections. Pure calculation.
- `degrees.py`: degree theory, critical degrees, anaretic, early/late, Sabian
  degree number. Pure calculation and convention, no words.
- `transits.py`: transit aspects to a natal chart, applying/separating, exact-hit
  search (with retrograde passes), ingresses and stations, relationship
  activations.
- `interpretations/degree_readings.py`, `synastry_readings.py`,
  `transit_readings.py`, with content in `content/degrees.json`,
  `content/synastry.json`, `content/relationship_types.json`, `content/transits.json`.
- `accounts.py` (Flask blueprint) + `storage.py`: users, charts, comparisons in
  SQLite; birth data encrypted at rest; per-user access checks on every query.

## Conventions (documented and tested)

- **Degree theory** (the popular "degree theory" method): the whole degree
  shown (17°32' → 17) maps to a sign by counting from Aries = 1:
  1, 13, 25 Aries · 2, 14, 26 Taurus · … · 5, 17, 29 Leo · … · 0, 12, 24 Pisces.
  This matches the example in the brief. A modern internet-era method, kept
  apart from every traditional technique.
- **Critical degrees**: the traditional modality-based set from the lunar
  mansions (cardinal 0°, 13°, 26°; fixed 8–9°, 21–22°; mutable 4°, 17°), plus
  29° (anaretic) and 0° (initial).
- **Sabian symbols**: a position belongs to the *next* whole degree
  (17°32' Leo → "Leo 18"; exact 17°00'00" → "Leo 17"; 0°00' → 1).
  Symbol texts are **not** shipped: no licensed, verifiable source is in the
  project, and writing 360 symbols from memory risks wrong text. The mapping
  and a content slot are implemented.
- **Synastry orbs** are tighter than natal; **transit orbs** depend on the
  transiting planet. All orbs live in one table each and are configurable.
- **Relationship type** is only a parameter of the words. Calculation results
  are cached by input and are identical across types (tested).

## Order of work

The brief's order is kept except for two moves, because of dependencies:

1. Engine (exact degrees, general aspects, sky at any moment).
2. **Degree analysis before synastry:** synastry readings include the degree layer.
3. **App navigation + person picker + guest library in memory** before synastry:
   every later feature needs "choose a person".
4. Synastry.
5. Transits, timeline, relationship transits.
6. Accounts, saved library (max 50), saved comparisons, opt-in browser library.
7. Integration and the full user-journey test.

## Storage and privacy design

- Guest: charts live in page memory only. Nothing is written to disk or to the
  browser unless the person chooses "Save on this device" or signs in.
- Browser library: `localStorage`, clearly labelled "only on this device, lost
  if browser data is cleared". Separate from the account library.
- Account library: SQLite `instance/accounts.sqlite`. Passwords hashed with
  scrypt (werkzeug). Birth data and names encrypted with Fernet (AES +
  HMAC) using a key in `instance/`, which is never served and is git-ignored.
  Session cookie HttpOnly, SameSite=Strict. Mutating requests need a custom
  header (CSRF defence). Login attempts are rate limited. Chart ids are random
  and URLs never contain birth data. Deleting a chart deletes the comparisons
  that use it; deleting the account deletes everything.
- Server-side calculation cache: in memory only, bounded, never written to disk.
