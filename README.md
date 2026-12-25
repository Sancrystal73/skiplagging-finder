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

- **OpenFlights** public airports/routes data (`data/`, downloaded from
  github.com/jpatokal/openflights) — route network for AA, DL, UA, WN,
  AS, B6, F9, NK, AC, WS, Porter (PD), HA.
- **Curated hub knowledge** per carrier and a leisure/big-market list,
  in `build_candidates.py`.
- A small **supplement list** of modern routes missing from OpenFlights
  (its network data is dated; e.g. Air Canada AUS–YYZ).

Coverage: 123 major US/Canada airports as origin/destination/beyond;
~57k scored (origin, hidden-city, beyond, carrier) triples.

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
- **AUS→YYZ**: YOW surfaces at #8 (score 74, AC). New York beyonds
  (LGA/JFK/EWR, score 88) rank above it because NYC is a bigger, more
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
- Route data is dated (OpenFlights) plus a small curated supplement;
  a listed connection may no longer operate, and new routes may be
  missing. Verify the itinerary exists when checking fares. Known stale
  items as of Dec 2026: Spirit (NK) ceased operations May 2026, so all
  NK rows are defunct; Air Canada ended YYZ–JFK in June 2026; the
  AA AUS–YYZ supplement entry is a Porter-operated codeshare, not AA
  metal; AA/UA LAX–SJC no longer operate (WN/AS/DL/F9 do).
- Scores compare candidates within a pair; they are not calibrated
  probabilities or expected savings.

Note: this repo ships candidates_top5.csv (top 5 beyonds per origin-destination pair). Run build_candidates.py to regenerate the full 60k-row candidates.csv locally.
