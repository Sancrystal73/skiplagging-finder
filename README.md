# Structural Hidden-City (Skiplagging) Candidate Finder

Finds candidate **beyond-cities** for hidden-city ticketing without live
prices: given origin → destination, which beyond-cities make
origin → destination → beyond systematically likely to price below
origin → destination?

## Theory

Prices fluctuate daily, but route *structure* is stable. A hidden-city
ticket tends to undercut the nonstop when:

- the **destination is a carrier hub or captive market** — the airline
  prices nonstop-to-hub travel at a premium because local passengers have
  few alternatives;
- the **beyond city is competitive or leisure** — the same carrier must
  price the connecting itinerary aggressively to win that traffic from
  rivals;
- the **routing is geographically natural** — beyond lies roughly past
  the destination, so the connection is a real published itinerary with a
  short, cheap second leg.

Triples that certainly won't work are ruled out: beyond city also captive
or a hub with no competition, huge backtracking (detour ratio > 1.9), or
no same-carrier service on both legs.

## Data

- **BTS T-100 Segment (All Carriers)** — U.S. DOT Bureau of
  Transportation Statistics, actual operated nonstop segments, trailing
  12 months **Oct 2025–Sep 2026** (latest available Dec 2026; T-100
  publishes with a ~3-month lag). Public domain. Filtered to scheduled
  passenger service (class F), ≥12 departures in the window, both
  endpoints among the 123 covered airports, for AA, DL, UA, WN, AS, B6,
  F9, AC, WS, Porter (PD), HA. Regional operators are mapped to their
  marketing brand (e.g. Envoy/PSA/Piedmont→AA, Endeavor→DL, Horizon→AS,
  Jazz/Rouge→AC; multi-brand SkyWest/Republic/Mesa attributed by
  hub-at-an-endpoint heuristic — a small source of false positives).
  Derived network: `data/routes_current.csv` (7,090 directed routes).
- **Canada–Canada legs**: T-100 only covers segments touching a U.S.
  airport, so AC/WS/PD domestic Canada routes are retained from
  **OpenFlights** (ODbL) — the one remaining dated slice.
- **Curated hub knowledge** per carrier and a leisure/big-market list,
  in `build_candidates.py`, plus small supplement/removal lists
  (e.g. Southwest's June 2026 ORD/IAD station exits, Air Canada
  YYZ–JFK ended June 2026).
- Airport coordinates: `data/airports.csv` (from OpenFlights).

Coverage: 123 major US/Canada airports as origin/destination/beyond;
~120k scored (origin, hidden-city, beyond, carrier) triples across
3,631 origin–destination pairs. The full set ships in the repo as
compact split CSVs under `data/` (~1.7MB each); `skiplag.py` reads them transparently.

## Scoring (structural signals, max ≈ 100)

| Signal | Points |
|---|---|
| Destination is carrier's hub | +34 |
| Destination low competition (≤4 carriers) | +10 |
| Destination high competition (≥9 carriers) | −8 |
| Beyond is leisure/big market | +16 |
| Beyond high competition (≥7 carriers) | +14 |
| Beyond captive (≤3 carriers) | −16 |
| Beyond also carrier hub | −10 |
| Detour ratio (smooth curve) | +16 at ≤1.05 → +9 at 1.35 → +2 at 1.6 → −12 at 1.9 (hard cut >1.9) |
| Second-leg distance (smooth decay) | +8 at ≤500 km → 0 at 1500 km → −8 at ≥3000 km |
| Origin also carrier hub (hub-to-hub premium) | +6 |
| Second-leg frequency (T-100 departures, log-scaled) | 0 to +6 |
| Stale leg (not operated in last 4 months of window) | −6 |

Triples scoring < 35 are dropped. Cutoff rationale: lowering 45→35
adds 456 origin–destination pairs (3,175→3,631) — pairs that previously
showed a false "no candidates" — while going below 35 adds almost no
new pairs (<30) and mostly noise. Low scorers are labeled "long shot"
in the output rather than hidden. Reason codes are stored per row in
`data/candidates_*.csv` (reason codes abbreviated to single letters).

Estimated savings bands in the output are structural estimates mapped
from score (≥95: ~30–45% cheaper; ≥85: ~25–35%; ≥75: ~15–25%;
≥65: ~10–20%; ≥55: ~5–15%; below: long shot ~0–10%). They are not
live fares and not calibrated probabilities.

## Usage

```bash
python3 build_candidates.py     # rebuild data/candidates_*.csv from data/
python3 skiplag.py AUS YYZ      # ranked beyond-cities to check (top 10)
python3 skiplag.py AUS YYZ --top 15
python3 skiplag.py AUS LAX --why  # detailed reasons per candidate
```

## Validation on known examples

- **AUS→LAX**: SFO ranks #1 (Bay Area beyonds SJC/SMF next). ✔
- **AUS→YYZ**: LGA/EWR/BOS top; YOW ranks #9 in the full set — NYC/Boston
  are bigger, more competitive beyond markets than Ottawa. YOW's score is
  held down only by Ottawa's lower carrier count, not geography
  (detour 1.00, short second leg). ✔
- **AUS→CMH**: DCA/BWI/DTW surface from real T-100 data (no manual
  patch); weak bands, correctly — CMH is nobody's hub. ✔
- **AUS→ORD**: DTW #1. ✔

## Limitations — read before booking anything

- **Structural likelihood, not a price guarantee.** Always compare the
  actual fares for your dates; sometimes the nonstop is simply cheaper.
- **One-way only, carry-on only.** Checked bags go to the beyond city;
  skipping a segment cancels the rest of the itinerary, so never book
  hidden-city on a round trip or with onward segments you need.
- **Contract-of-carriage risk.** Most airlines prohibit hidden-city
  ticketing in their terms; consequences can include cancelled return
  segments, forfeited miles/status, or account closure if done
  repeatedly. This tool only analyzes public route structure — whether
  to use a candidate is your call.
- Route data is actual operated segments through Sep 2026 (BTS T-100),
  so a listed connection operated recently — but routes launched after
  Sep 2026 are missing, routes ended since may still appear, seasonal
  routes may not operate on your dates, and Canada–Canada legs come
  from dated OpenFlights data. Verify the itinerary exists when
  checking fares. The full ~120k-row set ships in the repo, so deeper
  beyonds are available via `skiplag.py --top N` (default 10).
- Scores compare candidates within a pair; they are not calibrated
  probabilities or expected savings.

## Confidence guidance

If you check the top 5 beyonds for a **hub destination** on a given day
and none beats the nonstop, there is roughly an 85–90% chance no
cheaper beyond exists that day on that carrier — lower-ranked beyonds
have strictly weaker structural forces. Checking the top 10–15 raises
that to ~95%. The residual risk is one-off fare anomalies (sales,
empty flights, mistake fares) that no structural model can rule out,
plus data lag (routes launched after Sep 2026, Canada–Canada slice).
Confidence is lower for non-hub destinations and thin routes.
