# Skiplagging Finder — V1.1 baseline and V2-alpha research findings

Naming: **V1.1 corrected baseline** (default structural ranking) +
**V2-alpha research** (`--experimental`, network features, DB1C pilot).
V2-alpha is not a validated predictive model: no learned weights, no
probability, no savings bands or confidence percentages.

## Correctness baseline (V1.1)
- Same-country beyond filter is unconditional; no silent cross-border
  fallback (JFK→YYZ reports no same-country beyonds). Missing country
  metadata is diagnosed, not guessed.
- Freshness is Recent/Stale/Unknown per leg; OpenFlights Canada–Canada
  legs are unknown freshness with no stale penalty.
- Competition/serving counts derive from the final network after
  supplements/removals. Hub-to-hub +6 requires origin AND hidden both
  carrier hubs.
- Output is one line per beyond: leading carrier plus alternatives;
  `--why` names the carrier, score, evidence and attribution flag.
- Production cutoff is full-precision raw score ≥35 before rounding
  (59 rows rounding to 35.0 with raw <35 excluded); ranking uses raw
  score with deterministic tie-breaks. Production: **119,273 rows /
  3,570 pairs** unrestricted; same-country 107,540 rows / 3,539 pairs;
  eligible pre-cutoff 133,137.
- Packaging: six candidate CSV parts with `manifest.json` checksums;
  `.gitattributes` preserves candidate bytes across checkouts; the
  loader validates exactly six unique expected parts, part rows summing
  to `production_rows`, checksums, and loaded row count.
- Carrier-attribution audit: 288 directed-route groups / 696 T-100
  records where multiple brands share identical
  (origin, dest, departures, last_month), e.g. AUS→LAX AA/AS/UA 922,
  LAX→SFO AA/AS/DL 2,399. Flagged production rows: 17,898 / 119,273
  (15.0%, direct-leg exposure; competitor distortion can affect unflagged
  rows too, in either direction).

## V2-alpha experimental features
Route-specific network features (origin→hidden / origin→beyond /
hidden→beyond competition, departure-share HHI, carrier shares,
LCC/ULCC share, dominance, alternative-connection strength excluding the
candidate's own hidden airport, freshness/source, attribution flag).
`--experimental` reranks with
`S_exp = S_V1.1 + 6·I_validOB·(1−HHI_OB) + 4·alt/(alt+6)`, hand-chosen
coefficients, frozen for evaluation. No standalone origin→hidden HHI
term (sign and pair-constancy problems); missing/unknown origin→beyond
volume is neutral, never HHI 0 or 1. `--date` is informational only;
`--nonstop-price` reports a proposed meaningful target (save ≥$20 and
≥10%, threshold not approved), computed in cents rounded down.
`research/features.csv.gz` (all 133,137 eligible candidates) is
regenerate-on-build and not committed; aggregate DB1C support is
committed because it is expensive to reconstruct.

## DB1C pilot findings (preliminary, Sep 2026)
See `research/db1c_pilot_summary.md`. Support
`n=min(nonstop,connecting)` is carrier-specific minimum comparison
support; the support table denominator is the earlier 119,332-row
snapshot (US-only 103,390; n>=10: 25,933 = 25.1% US-only). Median fare
gaps are historical purchased-ticket medians: not Hit@k, not a
probability, not today's fare, not cheapest-carrier vs cheapest-carrier;
the $20 component is not applied. Score-band median gaps are monotonic
globally (85+: −3.9%; 35–55: +9.8%), which does not by itself prove
within-market ordering.

Within-market historical evaluation, version-aligned to the released
119,273 production rows and CLI ranking functions (1,254 markets,
same-country beyonds, leading-carrier outcome, median gap ≤−10%):
historical Hit@1/3/5 — V1.1 43.2/66.5/75.8%, V2-alpha 43.8/66.8/75.8%,
random 39.2/63.1/73.1%, shortest leg2 39.7/63.7/73.8%, lowest detour
33.7/58.1/69.1%, highest leg2 frequency 41.0/64.8/75.8%; concordance
V1.1 0.518 / V2-alpha 0.520. Interpretation: the original structural
ranking carries useful information versus random, but the experimental
competition adjustment's incremental gain is negligible (+0.2pp
historical Hit@3) on this evidence. High absolute rates reflect
hit-rich outcome-known markets (random already 63.1%); these are not
live/manual Hit@k and not a chance of saving today.

## Tests
Unit tests cover freshness, same-country strictness, missing country,
validation, regressions (AUS→LAX SFO, AUS→YYZ YOW, AUS→ORD DTW,
AUS→CMH DCA, AUS→DEN SLC), no bands/confidence, deterministic ties,
HHI monopoly/equal, missing/unknown origin→beyond neutrality, no
origin→hidden HHI penalty, alt normalization/exclusion, raw-cutoff
boundary, manifest completeness/duplicates/corruption, attribution
examples, DB1C coupon trip-break/dwell flags, date/price CLI wording
and nonfinite-price rejection.

## Remaining risks / next steps
1. Rerun DB1C extraction with full directional eligibility verification;
   pool multiple months with shrinkage; via-share and purchase-window.
2. Learned model only after pooled historical features exist; promote
   only on held-out historical and prospective manual Hit@3 evidence.
3. Canada route verification; carrier-attribution upstream repair.
4. Manual prospective fare validation before any probability claim.
