#!/usr/bin/env python3
"""Rank hidden-city beyond candidates. Structural ranking; fares unverified.

Usage: python3 skiplag.py AUS YYZ [--top 10] [--why] [--any-country]
       [--date YYYY-MM-DD] [--nonstop-price 210] [--experimental]
Default = V1.1 corrected hand score (raw-score ranking). --experimental reranks with unvalidated
network-feature adjustment (documented in README); no probability is claimed.
"""
import argparse, csv, datetime, hashlib, json, math, os, re, sys
from collections import defaultdict
BASE=os.path.dirname(os.path.abspath(__file__))
REASON_TEXT={
 "DEST_IS_CARRIER_HUB":"hidden city is this carrier's hub",
 "DEST_LOW_COMPETITION":"hidden city has few competing carriers",
 "DEST_HIGH_COMPETITION":"hidden city already competitive",
 "BEYOND_LEISURE_OR_BIG_MARKET":"beyond is leisure/big market",
 "BEYOND_HIGH_COMPETITION":"many carriers compete at beyond",
 "BEYOND_CAPTIVE":"beyond is captive (bad sign)",
 "BEYOND_ALSO_HUB":"beyond is also this carrier's hub (bad sign)",
 "LOW_DETOUR":"beyond lies roughly past hidden city",
 "MODERATE_DETOUR":"moderate detour","HIGH_DETOUR":"large detour (bad sign)",
 "SHORT_SECOND_LEG":"short second leg","LONG_SECOND_LEG":"long second leg (bad sign)",
 "HUB_TO_HUB_PREMIUM":"origin and hidden city are both this carrier's hubs",
 "FREQUENT_SECOND_LEG":"frequent second leg",
 "STALE_LEG":"a T-100 leg last operated <=2026-05 in snapshot (may have ended/seasonal)"}
CODE_REASONS={chr(65+i):n for i,n in enumerate([
 "DEST_IS_CARRIER_HUB","DEST_LOW_COMPETITION","BEYOND_LEISURE_OR_BIG_MARKET",
 "BEYOND_HIGH_COMPETITION","LOW_DETOUR","SHORT_SECOND_LEG","FREQUENT_SECOND_LEG",
 "HUB_TO_HUB_PREMIUM","MODERATE_DETOUR","BEYOND_ALSO_HUB","STALE_LEG",
 "HIGH_DETOUR","LONG_SECOND_LEG","DEST_HIGH_COMPETITION","BEYOND_CAPTIVE"])}

def valid_airport(code):
    return bool(re.fullmatch(r"[A-Z]{3}",code or ""))
def alt_normalized(alt):
    return 4*alt/(alt+6) if alt>0 else 0.0
def experimental_adjustment(r):
    """V2-alpha unvalidated adjustment, only with --experimental.
    S_exp = S_corrected + 6*I_validOB*(1-HHI_OB) + min(4,A_normalized).
    No standalone O->H HHI term: concentrated O->H may support a premium
    (penalty sign was reversed) and it is pair-constant, so it cannot
    reorder beyonds within a pair. I_validOB requires an O->B nonstop with
    known departure volume and a defined HHI; missing/unknown volume is
    neutral (0), never treated as HHI 0 or 1. A_normalized saturates to
    [0,4); alt_strength excludes the candidate's own hidden airport."""
    def f(k):
        try: return float(r.get(k) or 0)
        except ValueError: return 0.0
    valid_ob = (str(r.get("ob_nonstop_exists"))=="1"
                and str(r.get("ob_volume_unknown"))!="1"
                and r.get("ob_hhi") not in ("",None))
    ob_term = 6*(1-f("ob_hhi")) if valid_ob else 0.0
    return round(ob_term + min(4,alt_normalized(f("alt_strength"))),4)
def base_score(r):
    try: return float(r.get("score_raw") or r["score"])
    except (KeyError,ValueError): return float(r["score"])
def rank_rows(rows, experimental=False):
    by=defaultdict(list)
    for r in rows: by[r["beyond"]].append(r)
    def key(item):
        beyond,rs=item
        best=max(base_score(r)+(experimental_adjustment(r) if experimental else 0) for r in rs)
        return (-best,beyond)
    return sorted(by.items(),key=key)
def same_country_filter(rows,country,dest):
    """Return (rows,error). Unconditional: never silent unrestricted fallback."""
    dc=country.get(dest)
    if not dc: return [],f"Missing country metadata for {dest}; cannot apply same-country default. Use --any-country to search unrestricted."
    same=[r for r in rows if country.get(r["beyond"])==dc]
    if rows and not same:
        return [],f"No same-country ({dc}) beyond candidates for this pair. Use --any-country to see cross-border beyonds."
    missing=[r["beyond"] for r in rows if not country.get(r["beyond"])]
    if missing: return same,f"Warning: missing country metadata for {','.join(sorted(set(missing)))}; excluded by same-country default."
    return same,None
def load_rows():
    mpath=os.path.join(BASE,"data","manifest.json")
    if not os.path.exists(mpath): sys.exit("data/manifest.json missing — run build_candidates.py first")
    manifest=json.load(open(mpath)); rows=[]
    parts=manifest.get("parts")
    expected=[f"candidates_{i}.csv" for i in range(1,7)]
    if not isinstance(parts,list) or [x.get("file") for x in parts if isinstance(x,dict)]!=expected or len(parts)!=6:
        sys.exit("candidate manifest must list exactly six unique parts candidates_1.csv..candidates_6.csv — run build_candidates.py")
    prod=manifest.get("production_rows")
    if not isinstance(prod,int) or sum(x.get("rows",-1) for x in parts)!=prod:
        sys.exit("candidate manifest part rows do not sum to production_rows — run build_candidates.py")
    for part in parts:
        path=os.path.join(BASE,"data",part["file"])
        if not os.path.exists(path): sys.exit(f"candidate data part missing: {part['file']} — run build_candidates.py")
        if hashlib.sha256(open(path,"rb").read()).hexdigest()!=part["sha256"]:
            sys.exit(f"candidate data part checksum mismatch: {part['file']} — run build_candidates.py")
        with open(path,newline="") as f: part_rows=list(csv.DictReader(f))
        if len(part_rows)!=part["rows"]: sys.exit(f"candidate data row-count mismatch: {part['file']}")
        rows.extend(part_rows)
    if len(rows)!=prod: sys.exit("loaded candidate rows do not equal production_rows — run build_candidates.py")
    return rows
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("origin"); ap.add_argument("destination")
    ap.add_argument("--top",type=int,default=10); ap.add_argument("--why",action="store_true")
    ap.add_argument("--any-country",action="store_true")
    ap.add_argument("--date"); ap.add_argument("--nonstop-price",type=float)
    ap.add_argument("--experimental",action="store_true",help="unvalidated network-feature rerank")
    args=ap.parse_args()
    origin,dest=args.origin.upper(),args.destination.upper()
    if not valid_airport(origin) or not valid_airport(dest): ap.error("airport codes must be 3 letters, e.g. AUS YYZ")
    if args.top<=0: ap.error("--top must be positive")
    if args.nonstop_price is not None and (not math.isfinite(args.nonstop_price) or args.nonstop_price<=0): ap.error("--nonstop-price must be a finite positive number")
    days=None
    if args.date:
        try: days=(datetime.date.fromisoformat(args.date)-datetime.date.today()).days
        except ValueError: ap.error("--date must be YYYY-MM-DD")
    all_rows=load_rows()
    rows=[r for r in all_rows if r["origin"]==origin and r["hidden_city"]==dest]
    if rows and not args.any_country:
        country={}
        with open(os.path.join(BASE,"data","airports.csv"),newline="") as f:
            country={r["iata"]:r["country"] for r in csv.DictReader(f)}
        rows,err=same_country_filter(rows,country,dest)
        if err: print(err)
        if not rows: return
    if not rows:
        known={r["origin"] for r in all_rows}|{r["hidden_city"] for r in all_rows}
        print(f"No structural candidates for {origin}->{dest}.")
        if origin not in known or dest not in known: print("Airport code not in covered set (123 major US/Canada airports).")
        return
    ranked=rank_rows(rows,args.experimental)
    mode="V2-alpha experimental rerank (unvalidated)" if args.experimental else "V1.1 structural ranking"
    print(f"{origin} -> {dest}: book to BEYOND, get off at {dest} ({mode}; fares unverified — check manually)")
    if days is not None: print(f"Departure in {days} days. Date is informational only and does not affect scoring or ranking.")
    if args.nonstop_price:
        target=math.floor((args.nonstop_price-max(20,0.10*args.nonstop_price))*100)/100
        print(f"Nonstop ${args.nonstop_price:.2f} to beat; proposed meaningful target <= ${target:.2f} (save >=$20 and >=10%, threshold not yet approved).")
    for i,(beyond,rs) in enumerate(ranked[:args.top],1):
        rs=sorted(rs,key=lambda r:(-(base_score(r)+(experimental_adjustment(r) if args.experimental else 0)),r["carrier"]))
        best=rs[0]; others=sorted({r["carrier"] for r in rs[1:]})
        line=f"{i}. {beyond} — {best['carrier']}"
        if others: line+=f" | also {'/'.join(others)}"
        print(line)
        if args.why:
            codes=best["reasons"].split(";") if ";" in best["reasons"] else [CODE_REASONS.get(c,c) for c in best["reasons"]]
            why="; ".join(REASON_TEXT.get(x,x) for x in codes if x)
            print(f"   carrier {best['carrier']} score {best['score']}"
                  +(f" experimental adj {experimental_adjustment(best):+}" if args.experimental else "")
                  +f"; detour {best['detour_ratio']}, legs {best['leg1_km']}km + {best['leg2_km']}km; {why}")
            src={'t':'t100','o':'openflights_ca','c':'curated'}; fr={'r':'recent','s':'stale','u':'unknown'}
            print(f"   evidence leg1 {src.get(best.get('src1'),'?')}/{fr.get(best.get('fresh1'),'?')}, leg2 {src.get(best.get('src2'),'?')}/{fr.get(best.get('fresh2'),'?')}; "
                  f"O->H carriers {best.get('oh_carriers','?')} HHI {best.get('oh_hhi','?')}, "
                  f"O->B carriers {best.get('ob_carriers','?')} HHI {best.get('ob_hhi') or 'undefined'} "
                  f"(nonstop_exists {best.get('ob_nonstop_exists','?')}, volume_unknown {best.get('ob_volume_unknown','?')}), "
                  f"alt {best.get('alt_strength','?')}, attribution_flag {best.get('attr_flag','?')}")
if __name__=="__main__": main()
