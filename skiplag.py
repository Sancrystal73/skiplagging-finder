#!/usr/bin/env python3
"""Rank hidden-city beyond-city candidates for an origin->destination pair.

Usage: python3 skiplag.py AUS YYZ [--top 10]
Structural likelihood only (route network + hub/captive-market signals),
NOT live prices. See README.md.
"""
import argparse, csv, glob, gzip, os, sys
from collections import defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
REASON_TEXT = {
 "DEST_IS_CARRIER_HUB": "destination is this carrier's hub (nonstop-to-hub premium)",
 "DEST_LOW_COMPETITION": "destination has few competing carriers (captive market)",
 "DEST_HIGH_COMPETITION": "destination already competitive (weaker hidden-city edge)",
 "BEYOND_LEISURE_OR_BIG_MARKET": "beyond city is a leisure/big market priced aggressively",
 "BEYOND_HIGH_COMPETITION": "many carriers compete at beyond city",
 "BEYOND_CAPTIVE": "beyond city is captive (bad sign)",
 "BEYOND_ALSO_HUB": "beyond city is also a hub of this carrier (bad sign)",
 "LOW_DETOUR": "beyond lies roughly past destination (natural connecting fare)",
 "MODERATE_DETOUR": "moderate detour past destination",
 "HIGH_DETOUR": "large detour/backtracking (bad sign)",
 "SHORT_SECOND_LEG": "short, cheap second leg",
 "LONG_SECOND_LEG": "long second leg (bad sign)",
 "HUB_TO_HUB_PREMIUM": "origin is also this carrier's hub (hub-to-hub fares run high)",
 "FREQUENT_SECOND_LEG": "many daily flights on second leg (more fare buckets)",
 "STALE_LEG": "a leg was not operated in the last 4 months of data (may have ended/seasonal)",
}
# Single-letter reason codes used in the shipped split CSVs (see builder).
CODE_REASONS = {chr(65+i): name for i, name in enumerate([
 "DEST_IS_CARRIER_HUB","DEST_LOW_COMPETITION","BEYOND_LEISURE_OR_BIG_MARKET",
 "BEYOND_HIGH_COMPETITION","LOW_DETOUR","SHORT_SECOND_LEG","FREQUENT_SECOND_LEG",
 "HUB_TO_HUB_PREMIUM","MODERATE_DETOUR","BEYOND_ALSO_HUB","STALE_LEG",
 "HIGH_DETOUR","LONG_SECOND_LEG","DEST_HIGH_COMPETITION","BEYOND_CAPTIVE"])}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("origin"); ap.add_argument("destination")
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--why", action="store_true", help="show detailed reasons")
    ap.add_argument("--any-country", action="store_true",
                    help="allow beyond cities in a different country than the destination")
    args = ap.parse_args()
    origin, dest = args.origin.upper(), args.destination.upper()
    # Full candidate set ships as compact split CSVs under data/;
    # a locally rebuilt candidates.csv(.gz) is also accepted.
    parts = sorted(glob.glob(os.path.join(BASE, "data", "candidates_*.csv")))
    single = next((os.path.join(BASE, n) for n in
                   ("candidates.csv.gz", "candidates.csv")
                   if os.path.exists(os.path.join(BASE, n))), None)
    if not parts and not single:
        sys.exit("candidates data missing — run build_candidates.py first")
    all_rows = []
    for path in parts or [single]:
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt", newline="") as f:
            all_rows.extend(csv.DictReader(f))
    rows = [r for r in all_rows
            if r["origin"] == origin and r["hidden_city"] == dest]
    # Default: beyond city in the same country as the destination.
    # Cross-border beyonds (e.g. AUS->YYZ->LGA) drag in preclearance/
    # customs and baggage complications at the hidden city; domestic
    # beyonds (AUS->YYZ->YOW) are the clean skiplag. --any-country lifts this.
    if rows and not args.any_country:
        country = {}
        apath = os.path.join(BASE, "data", "airports.csv")
        if os.path.exists(apath):
            with open(apath, newline="") as f:
                country = {r["iata"]: r["country"] for r in csv.DictReader(f)}
        dest_country = country.get(dest)
        if dest_country:
            same = [r for r in rows if country.get(r["beyond"]) == dest_country]
            if same:
                rows = same
    if not rows:
        known = {r["origin"] for r in all_rows} | {r["hidden_city"] for r in all_rows}
        print(f"No structural candidates for {origin}->{dest}.")
        if origin not in known or dest not in known:
            print("One of those airport codes is not in the covered set "
                  "(123 major US/Canada airports) — check the code.")
        else:
            print("No same-carrier nonstop into the destination with a "
                  "plausible beyond in the route data, or every beyond "
                  "scored too low (captive/huge detour). Hidden-city "
                  "savings here are unlikely; try a nearby hub destination.")
        return
    # aggregate best score per beyond city, list carriers to check
    by_beyond = defaultdict(list)
    for r in rows:
        by_beyond[r["beyond"]].append(r)
    ranked = sorted(by_beyond.items(),
                    key=lambda kv: -max(float(r["score"]) for r in kv[1]))
    # Estimated savings band from structural score (not live prices):
    # hub premium + competitive beyond markets historically price the
    # connecting fare well below the nonstop-to-hub fare.
    # Bands recalibrated Dec 2026 after frequency/smoothing raised scores
    # ~5pts: only ~0.6% of triples reach 95, ~2.6% reach 90.
    def est_savings(score):
        if score >= 95: return "~30-45% cheaper"
        if score >= 85: return "~25-35% cheaper"
        if score >= 75: return "~15-25% cheaper"
        if score >= 65: return "~10-20% cheaper"
        if score >= 55: return "~5-15% cheaper"
        return "long shot, ~0-10% cheaper"
    print(f"{origin} -> {dest}: book to BEYOND, get off at {dest} (est. savings vs nonstop, structural — verify fare)")
    for i, (beyond, rs) in enumerate(ranked[:args.top], 1):
        best = max(rs, key=lambda r: float(r["score"]))
        carriers = "/".join(sorted({r["carrier"] for r in rs}))
        print(f"{i}. {beyond} ({carriers}) — {est_savings(float(best['score']))}")
        if args.why:
            codes = best["reasons"].split(";") if ";" in best["reasons"] else \
                [CODE_REASONS.get(c, c) for c in best["reasons"]]
            why = "; ".join(REASON_TEXT.get(x, x) for x in codes if x)
            print(f"   detour {best['detour_ratio']}, legs {best['leg1_km']}km + {best['leg2_km']}km; {why}")

if __name__ == "__main__":
    main()
