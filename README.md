# Ephemera

A natal chart calculator that shows its working. Positions, houses and aspects
are computed from the Swiss Ephemeris, and every number — including the orb on
every aspect — is printed rather than hidden behind an interpretation.

## Run it

```bash
cd astro-depth
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000

To test the maths without a browser at all:

```bash
python chart.py
```

That prints a full sample chart as JSON. Useful when something looks wrong and
you need to know whether the bug is in the calculation or in the drawing.

## How the pieces fit

```
browser  ──POST /api/chart──▶  app.py  ──▶  chart.py  ──▶  Swiss Ephemeris
   ▲                                                              │
   └──────────────────  JSON chart  ◀───────────────────────────  ┘
```

| File               | Language | Responsibility                                      |
|--------------------|----------|-----------------------------------------------------|
| `chart.py`         | Python   | All astronomy and astrology. Knows nothing about HTTP. |
| `app.py`           | Python   | Validates requests, returns JSON. Deliberately thin. |
| `static/index.html`| HTML     | Structure only.                                      |
| `static/style.css` | CSS      | All visual decisions, driven by tokens in `:root`.   |
| `static/app.js`    | JS       | Fetches the JSON, fills the tables, draws the wheel. |

The reason `chart.py` never imports Flask is that it makes the logic portable.
You can call it from a script, a test, a different web framework, or a Java
service, without changing it.

## The five calculation steps

1. **Julian Day.** Birth date + time + zone → UTC → one continuous day count.
   Time zones and daylight saving are handled by `zoneinfo`, not by hand.
2. **Bodies.** Ask the ephemeris for each planet's zodiac longitude and daily
   speed. Negative speed means retrograde.
3. **Houses.** Depend on birth *place* and are very sensitive to birth *time* —
   the frame rotates roughly 1° every four minutes.
4. **Aspects.** Compare every pair of bodies, keep the angles that fall within
   orb, and record how far off exact they are.
5. **Balance.** Count element and modality distribution.

## Where the depth is

Most free sites give you a sun sign and a paragraph. This one gives you:

- six house systems, switchable, because they genuinely disagree
- the exact orb on every aspect, plus whether it is applying or separating
- essential dignities, derived rather than hard-coded
- the Julian Day and UTC moment, so the result is reproducible
- an unaspected body is reported as such instead of silently omitted

## Next things worth building

- **Geocoding**: type a city, get coordinates and time zone automatically.
- **Chart patterns**: t-squares, grand trines, stelliums — these are just
  aspect combinations, so they are pure logic on data you already have.
- **Transits**: run the same calculation for today, and aspect it against the
  natal chart. Almost no new code, big feature.
- **Save charts**: SQLite, then a real database.
- **Tests**: `pytest` against a few published charts with known positions.

## Accuracy note

Moshier mode is accurate to about one arcsecond between 1800 and 2100. If you
ever need dates outside that range, download the Swiss Ephemeris data files and
switch `FLG_MOSEPH` to `FLG_SWIEPH` in `chart.py`.
