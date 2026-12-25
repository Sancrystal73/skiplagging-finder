#!/usr/bin/env python3
"""Rank hidden-city beyond-city candidates for an origin->destination pair.

Usage: python3 skiplag.py AUS YYZ [--top 10]
Structural likelihood only (route network + hub/captive-market signals),
NOT live prices. See README.md.
"""
import argparse, csv, os, sys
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
}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("origin"); ap.add_argument("destination")
    ap.add_argument("--top", type=int, default=10)
    args = ap.parse_args()
    origin, dest = args.origin.upper(), args.destination.upper()
    path = os.path.join(BASE, "candidates.csv")
    if not os.path.exists(path):
        path = os.path.join(BASE, "candidates_top5.csv")
    if not os.path.exists(path):
        sys.exit("candidates data missing — run build_candidates.py first")
    rows = [r for r in csv.DictReader(open(path))
            if r["origin"] == origin and r["hidden_city"] == dest]
    if not rows:
        print(f"No structural candidates for {origin}->{dest}. "
              "Either no same-carrier connection exists in the network data, "
              "or every beyond city scored too low (captive/huge detour).")
        return
    # aggregate best score per beyond city, list carriers to check
    by_beyond = defaultdict(list)
    for r in rows:
        by_beyond[r["beyond"]].append(r)
    ranked = sorted(by_beyond.items(),
                    key=lambda kv: -max(float(r["score"]) for r in kv[1]))
    print(f"Hidden-city candidates: book {origin} -> {dest} -> BEYOND, get off at {dest}")
    print("(structural likelihood, not live prices — check fares before booking)\n")
    for i, (beyond, rs) in enumerate(ranked[:args.top], 1):
        best = max(rs, key=lambda r: float(r["score"]))
        carriers = ", ".join(sorted({r["carrier"] for r in rs}))
        why = "; ".join(REASON_TEXT.get(x, x) for x in best["reasons"].split(";") if x)
        print(f"{i}. Beyond: {beyond}  score {best['score']}  check: {carriers}")
        print(f"   detour ratio {best['detour_ratio']}, legs {best['leg1_km']}km + {best['leg2_km']}km")
        print(f"   why: {why}")

if __name__ == "__main__":
    main()
