# Structural Hidden-City (Skiplagging) Candidate Finder — V1.1 corrected baseline + V2-alpha research

Finds candidate **beyond-cities** for hidden-city ticketing without live
prices: given origin → destination, which beyond-cities might make
origin → destination → beyond price below origin → destination?
V1.1 is the corrected hand-score baseline. V2-alpha is unvalidated
research (network features + DB1C pilot), not a validated predictive model.

## Theory

Prices fluctuate daily, but route *structure* is stable. A hidden-city
ticket tends to undercut the nonstop when:

- the **destination is a carrier hub or less competitive market** —
  nonstop-to-hub fares may carry a premium;
- the **beyond city is competitive or leisure** — connecting fares there
  may face more price pressure;
- the **routing is geographically natural** — beyond lies roughly past
  the destination with a short second leg. Geography alone does not prove
  a published, schedule-compatible, bookable through itinerary exists;
  segment existence is not itinerary availability.

Heuristic filters drop some triples: detour ratio > 1.9, first leg
<250 km, or no same-carrier service on both legs. Captive/hub beyonds are
penalized in scoring, not excluded; a filter is not proof a fare cannot work.

## Data

- **BTS T-100 Segment (All Carriers)** — U.S. DOT Bureau of
  Transportation Statistics, actual operated nonstop segments, trailing
  12 months **Oct 2025–Sep 2026** (snapshot in this repo; check BTS for
  newer releases before relying on recency). Public domain. Filtered to scheduled
  passenger service (class F), ≥12 departures in the window, both
  endpoints among the 123 covered airports, for AA, DL, UA, WN, AS, B6,
  F9, AC, WS, Porter (PD), HA. Regional operators are mapped to their
  marketing brand (e.g. Envoy/PSA/Piedmont→AA, Endeavor→DL, Horizon→AS,
  Jazz/Rouge→AC; multi-brand SkyWest/Republic/Mesa attributed by
  hub-at-an-endpoint heuristic — see attribution audit below; not small).
  Derived network: `data/routes_current.csv` (7,090 directed routes).
- **Canada–Canada legs**: T-100 only covers segments touching a U.S.
  airport, so AC/WS/PD domestic Canada routes are retained from
  **OpenFlights** (ODbL) — the one remaining dated slice.
- **Curated hub knowledge** per carrier and a leisure/big-market list,
  in `build_candidates.py`, plus small supplement/removal lists
  (e.g. Southwest's June 2026 ORD/IAD station exits, Air Canada
  YYZ–JFK ended June 2026).
- Airport coordinates: `data/airports.csv` (from OpenFlights).

Coverage: 123 major US/Canada airports. Shipped production set (raw
score ≥35): 119,273 carrier-specific rows in six CSVs under `data/`
across 3,570 origin–hidden pairs unrestricted; same-country subset
107,540 rows / 3,539 pairs. Eligible pre-cutoff: 133,137 rows (see
`data/manifest.json`); the builder regenerates the eligible set and the
research feature matrix (`research/features.csv.gz`, regenerate-on-build,
not committed). `skiplag.py` reads the six production parts
transparently and validates manifest completeness/checksums.

## V1.1 scoring (hand-chosen structural points; observed max raw ≈109.8)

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
| Origin AND destination both carrier hubs | +6 |
| Second-leg frequency (T-100 departures, log-scaled) | 0 to +6 |
| Stale T-100 leg (not operated in last 4 months) | −6; OpenFlights/curated freshness = unknown, no penalty |

Production cutoff is full-precision raw score ≥35 before rounding
(59 rows rounding to 35.0 with raw <35 are excluded); displayed score is
rounded, ranking uses raw score with deterministic key tie-breaks.
All 133,137 eligible pre-cutoff candidates are written by the builder to
`research/features.csv.gz` for validation (regenerate-on-build; not
committed). Score is structural points,
not a probability or savings estimate. No savings bands or confidence
percentages are shown: they were removed Dec 28, 2026 as unvalidated.

## V2-alpha experimental network features (unvalidated research)

Builder derives route-specific features from directed routes/departures
(departures proxy, not seats/passengers): origin→hidden, origin→beyond and
hidden→beyond carrier counts, departure-share HHI (market concentration),
candidate carrier shares, LCC/ULCC share (2026 list; Porter is not ULCC),
hidden/beyond dominance, alternative-connection strength (rival carriers
via other connecting airports, excluding the candidate's own hidden
airport), freshness/source, detour/excess distance, attribution flag.
`--experimental` reranks with
`S_exp = S_corrected + 6·I_validOB·(1−HHI_OB) + min(4, A_normalized)`,
where `A_normalized = 4·alt/(alt+6)` (raw `min(4,alt)` capped 65% of
production rows). There is no standalone origin→hidden HHI penalty:
concentrated origin→hidden may support a premium, and the term is
pair-constant so it cannot reorder beyonds within a pair. `I_validOB`
requires an origin→beyond nonstop with known departure volume and defined
HHI; `ob_nonstop_exists` / `ob_volume_unknown` indicators are stored and
missing/unknown volume contributes neutrally, never as HHI 0 or 1.
It is an experiment to test, not a learned model and not a probability. `--date` reports booking horizon;
`--nonstop-price` reports the price to beat and proposed meaningful target
(save ≥$20 and ≥10%; threshold proposed, not approved). `--date` is
informational only and does not affect scoring or ranking. Manual Hit@3
means at least one worthwhile cheaper ticket appears within the first
three manual fare checks; historical Hit@3 in `research/` instead means
a historical median fare gap ≤−10% within the first three ranked
beyonds. Both grade ranking; neither is the ranking algorithm, and the
historical version is not a probability for today. DB1C pilot results
live under `research/`.

## Usage

```bash
python3 build_candidates.py     # rebuild data/candidates_*.csv from data/
python3 skiplag.py AUS YYZ      # ranked beyond-cities to check (top 10)
python3 skiplag.py AUS YYZ --top 15
python3 skiplag.py AUS LAX --why  # detailed reasons/evidence
python3 skiplag.py AUS LAX --experimental --date 2027-01-21 --nonstop-price 210
```

## Example rankings (not fare validation)

- AUS→LAX: SFO #1. AUS→YYZ same-country: YOW, YQB, YHZ, YUL first;
  `--any-country` shows LGA/EWR/BOS. JFK→YYZ has no same-country beyonds
  and now says so instead of silently showing US beyonds.
- AUS→ORD: DTW #1. AUS→CMH: DCA #1, weak structural score. AUS→DEN: SLC #1.

## Limitations — read before booking anything

- **Structural ranking, not a likelihood or price guarantee.** Always compare the
  actual fares for your dates; sometimes the nonstop is simply cheaper.
- **One-way only, carry-on only.** Checked bags go to the beyond city;
  skipping a segment cancels the rest of the itinerary, so never book
  hidden-city on a round trip or with onward segments you need.
- **Contract-of-carriage risk.** Most airlines prohibit hidden-city
  ticketing in their terms; consequences can include cancelled return
  segments, forfeited miles/status, or account closure if done
  repeatedly. This tool only analyzes public route structure — whether
  to use a candidate is your call.
- Route data is operated segments in the Oct 2025–Sep 2026 T-100 window;
  a listed leg operated sometime in that window, not necessarily recently
  or on your dates. Routes launched after Sep 2026 are missing, ended or
  seasonal routes may still appear, and Canada–Canada legs come from
  dated OpenFlights data with unknown freshness. Verify the itinerary exists when
  checking fares. The full ~120k-row set ships in the repo, so deeper
  beyonds are available via `skiplag.py --top N` (default 10).
- Scores compare candidates within a pair; they are not calibrated
  probabilities or expected savings.

## Confidence

No calibrated confidence percentage exists yet. If top candidates do not
beat the nonstop, a cheaper beyond may still exist. Manual fare checks
measuring Hit@1/Hit@3/Hit@5 are required before any percentage claim.
Carrier-attribution audit: `routes_current.csv` contains 288 directed-route
groups (696 T-100 records) where multiple brands share identical
(origin, dest, departures_12mo, last_month) — audit criterion for possible
regional-to-brand duplication, not proof. Examples: ABQ→LAX AA/AS/DL/UA
all 1,721 departures; AUS→LAX AA/AS/UA all 922; LAX→SFO AA/AS/DL all
2,399. Every candidate touching a flagged record carries `attr_flag=1`
(shown in `--why`): 17,898 / 119,273 production rows (15.0%; direct-leg
exposure only — flagged competitor records can also distort unflagged
rows). Competition, share, HHI and dominance features may be distorted
in either direction, not only inflated; upstream transform must be
audited before treating shares as exact.
