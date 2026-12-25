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
~90k scored (origin, hidden-city, beyond, carrier) triples across
3,175 origin–destination pairs.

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
| Detour ratio ≤1.15 / ≤1.35 | +16 / +9 |
| Detour ratio >1.6 | −12 (hard cut >1.9) |
| Second leg ≤700 km / >2500 km | +8 / −8 |
| Origin also carrier hub (hub-to-hub premium) | +6 |

Triples scoring < 45 are dropped. Reason codes are stored per row in
`candidates.csv` / `candidates.json`.

## Usage

```bash
python3 build_candidates.py     # rebuild dataset from data/
python3 skiplag.py AUS YYZ      # ranked beyond-cities to check
python3 skiplag.py AUS LAX --top 5
```

## Validation on known examples

- **AUS→LAX**: SFO surfaces in the top group (score 86 on AA, tied with
  SJC/SMF — all Bay Area beyonds past the LAX hub). ✔
- **AUS→YYZ**: YOW surfaces in the full set (score 74, AC). New York
  beyonds (LGA/EWR, score 88) rank above it because NYC is a bigger, more
  competitive beyond market than Ottawa — also plausible hidden-city
  candidates to check. YOW's score is held down only by Ottawa's lower
  carrier count, not by geography (detour 1.00, short second leg). ✔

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
  checking fares. The shipped `candidates_top5.csv` keeps only the top
  5 beyonds per pair; run `build_candidates.py` for the full ~90k-row
  set (deeper beyonds can occasionally win on a given day), and
  `skiplag.py --top N` controls how many are shown.
- Scores compare candidates within a pair; they are not calibrated
  probabilities or expected savings.

Note: this repo ships candidates_top5.csv (top 5 beyonds per origin-destination pair). Run build_candidates.py to regenerate the full ~90k-row candidates.csv locally.
