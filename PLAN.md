# Plan and status

## Done (December 2026)

**Phase 1: Foundation**
- Engine kept and extended: Chiron, aspects to the Ascendant and Midheaven,
  calculated sign periods for Uranus/Neptune/Pluto, a separation for every pair.
- Fixed: polar-latitude crash (falls back to Porphyry with a note); silent
  handling of clock times skipped or repeated by daylight saving (now detected,
  with a choice for repeated times); latitude/longitude 0 rejected as missing;
  Chiron missing on web requests (the ephemeris path is per-thread).
- Unknown birth time: noon chart, no houses or angles, uncertain signs and
  aspects marked.
- Worldwide city search (Open-Meteo, Photon fallback, cached), time zone from
  coordinates (timezonefinder), historical offsets from tzdata.

**Phase 2: Interactive chart**
- SVG wheel with clickable signs, houses, angles, planets and aspect lines;
  keyboard reachable; selection dims everything unrelated.
- Starfield background, reveal sequence, reduced-motion support.
- Responsive: side panel on desktop, stacked on tablet and phone.

**Phase 3: Interpretation system**
- Content in JSON, separate from code and UI. Combiner builds readings with
  five steps (represents → sign → house → together → everyday) for every point,
  plus sign, house, aspect and pair readings.
- 168 hand-written point-in-sign paragraphs; glossary terms explained inline.

**Phase 4: Experience**
- Overview with Big Three, how-to-explore, strongest aspects, element balance.
- Steps open one at a time; Back history; "relates to…" pair explorer.
- "The numbers" dialog keeps the original data tables.

**Phase 5: Expansion (December 2026)**: see `docs/EXPANSION_PLAN.md`
- Exact positions to the arcsecond everywhere; degree analysis section.
- Synastry with double wheel, relationship types, overlays, degree connections.
- Transits, timeline, stations and ingresses; relationship transits.
- Session / on-device / account chart library with encrypted storage.

## Next, in suggested order

1. **Content review.** Have someone who knows astrology read the texts,
   especially the planet-in-house combinations, which are assembled rather than
   individually written.
2. **Sabian symbol texts.** The degree mapping is done; the 360 symbol texts
   need a licensed or public-domain source before they can be shipped.
3. **Password reset.** Needs an email service; until then users are told to keep their password safe.
4. **Chart patterns.** T-squares, grand trines, stelliums: pure logic on aspects already calculated.
5. **A real-sky view.** Altitude/azimuth, to show what was actually above the horizon.
6. **Deployment.** A production server (waitress/gunicorn), HTTPS (the session cookie then
   becomes Secure automatically), rate limiting on `/api/places`, a backup plan for
   `instance/` and its key, and a licence decision for the Swiss Ephemeris (AGPL or commercial).
   Shareable chart links were dropped: birth data must not go in URLs.
