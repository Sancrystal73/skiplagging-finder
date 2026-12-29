# DB1C pilot — Sep 2026 (one month, PRELIMINARY)

Source: official BTS Origin & Destination Survey DB1C / O&D40 (40% sample),
Sep 2026 release 15 Dec 2026. Script: `db1c_pilot.py` (stdlib; range-downloads
only .csv.zip entries from BTS Azure blobs; raw in `research/raw/`, gitignored,
~1.5GB local). Support file: `db1c_candidate_support_202609.csv`.

**Preliminary label:** the extracted numbers below predate full directional
eligibility verification. The script now flags coupon-level ineligibility
(Viapoint, Trip_Break/Trip_Break_Provisional `X`, non-`A` CouponType,
invalid/>24h connecting dwell, multiple MktIDs = not one O→B market,
duplicate/out-of-range SeqNum), but ordered-coupon path equality against the
Ticket path is not yet verified and the pilot has not been rerun with the
new flags. Treat all counts/gaps as preliminary.

## Extraction (primary, Ticket file)
One-way, exactly 1 or 2 coupons, same marketing carrier, US MAJOR airports,
valid fare, no repeated airport; coupon Viapoint itineraries excluded.
- Ticket rows scanned: 12,037,388
- Passing initial extraction filters — nonstop O→H: 2,877,013; connecting O→H→B: 916,196 (not fully eligibility-verified; see preliminary label)
- Coupon rows scanned: 24,534,929; via coupons 72,793; excluded via itineraries 14,123
- Coupon field values (Sep 2026): Trip_Break `X` 19.15M / blank 5.38M;
  CouponType `A` 24.35M / `D` 187k / blank/E rare.
- Market-file directional sensitivity pass was interrupted; not complete.

## Candidate support
Support `n = min(n_nonstop, n_conn)` is the **minimum comparison support**:
the smaller side limits how well the two medians can be compared. It is
carrier-specific (same carrier both sides). Support file was built against
the previous 119,332-candidate snapshot (before raw-cutoff correction to
119,273); that snapshot is the denominator for the support table below.
The within-market analysis joins support to the corrected 119,273
production rows.

Canada-excluded denominator: 103,390 US-only candidates (15,942 candidates
touch Canada and have no public DB1C labels).

| support n | US-only candidates | share of US-only |
|---|---:|---:|
| >=100 | 196 | 0.2% |
| 30–99 | 6,268 | 6.1% |
| 10–29 | 19,469 | 18.8% |
| 1–9 | 39,227 | 37.9% |
| 0 | 38,230 | 37.0% |

n>=10: 25,933 (25.1% of US-only; 21.7% of all 119,332 incl. Canada).
n>=30: 6,464 (6.3% US-only). One month is sparse per exact triple;
multi-month pooling/shrinkage required.

## Fare gap interpretation limits
Gap = median(connecting) vs median(nonstop), same carrier, historical
purchased tickets. It is **not** Hit@k, not a probability, not today's fare,
and not cheapest-carrier vs cheapest-carrier. The two medians need not have
coexisted as offers on any date. The $20 meaningful-savings component is
**not** applied anywhere below.

n>=10 subset (25,933): gap quantiles %: q10 −42.1, q25 −22.2, median +3.4,
q75 +33.9, q90 +71.7. 46.7% have negative median gap; 36.5% are at ≤−10%
(median connecting fare at least 10% below median nonstop fare).

Score bands (n>=10) are monotonic globally: median gap by V1 score band —
85+: −3.9% (54.4% negative); 75–85: +0.1% (49.9%); 65–75: +5.8% (44.4%);
55–65: +6.1% (43.7%); 35–55: +9.8% (41.5%). Global monotonicity does **not**
prove within-market ordering quality; see within-market analysis in
`within_market_202609.json` (retrospective descriptive).

Examples (Sep 2026 medians, preliminary):
- AUS→LAX→SFO AA: nonstop $233.40 (n=647), conn $131.99 (n=8), gap −43.5% (unrounded medians; displayed medians give −43.4%).
  Connecting n=8 is **outside** the n>=10 subset; do not quote as supported.
- AUS→LAX→SFO DL: $250.40 (n=1,362) vs $309.33 (n=24), gap +23.5% — same route, different carrier, opposite sign; small-n example, not a general carrier effect estimate.
- AUS→LAX→SFO UA: $243.40 (n=640) vs $191.88 (n=13), gap −21.2%.
- AUS→ORD→DTW AA: $211.40 (n=985) vs $295.90 (n=2), +40.0% — thin conn n.
- AUS→DEN→SLC WN: $158.40 (n=1,314) vs $146.20 (n=15), −7.7%.
- AUS→YYZ→YOW: no DB1C support (Canada gap).
Gap percentages are rounded to 0.1%; medians to cents.

## Within-market ranking (retrospective descriptive)
`within_market.py`, version-aligned with the released CLI: production
rows loaded via `skiplag.load_rows()` (119,273 rows, manifest-validated,
production-rounded HHI; manifest SHA256 recorded in
`within_market_202609.json`), joined to aggregate support on
(origin, hidden, beyond, carrier); no DB1C rescan. Universe:
outcome-known rows (n_min>=10, median gap present), same-country beyonds
only; 1,254 O→H markets with ≥5 outcome-known distinct beyonds.
Carrier selection: leading carrier per beyond under each method
(V1.1/V2-alpha via released `rank_rows`/`experimental_adjustment`);
outcome is that leading carrier's historical median gap — never the best
historical carrier. Historical Hit@k = median gap ≤−10% within first k
ranked beyonds ($20 not applied); this is not live/manual Hit@k and not
a probability for today. Concordance is continuous-gap pairwise
concordance pooled over markets (gap ties excluded from denominator):
fraction of ranked pairs where the higher-ranked beyond has the lower
median gap.
Historical Hit@1/3/5: V1.1 43.2/66.5/75.8%; V2-alpha experimental
43.8/66.8/75.8%; random (simulated) 39.2/63.1/73.1%; shortest leg2
39.7/63.7/73.8%; lowest detour 33.7/58.1/69.1%; highest leg2 frequency
41.0/64.8/75.8%. Pairwise concordance V1.1 0.518, V2-alpha 0.520,
frequency-only 0.521. Outcome-known selection bias applies (random
already 63.1% at Hit@3); the experimental gain (+0.2pp Hit@3) is
negligible on this evidence and does not justify making it the default.

## Feasibility / risks
- Via-share and purchase-window completeness: not yet computed.
- Carrier mapping: marketing carrier used; attribution uncertainty remains.
- Storage/compute: ~1.5GB raw csv.zip local (gitignored, not in push set).
- Canada: no labels; separate structural/manual evaluation required.
- Next: rerun pilot with coupon eligibility flags + ordered-path check,
  pool multiple months with shrinkage, then manual fare validation.
