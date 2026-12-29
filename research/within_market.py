#!/usr/bin/env python3
"""Retrospective descriptive within-market ranking, Sep 2026 DB1C (preliminary).

Version-aligned with released CLI: production rows loaded via
skiplag.load_rows() (119,273 rows, manifest-validated, production-rounded
HHI), joined to DB1C aggregate support on (origin,hidden,beyond,carrier).
Support extract was built against the earlier 119,332-row snapshot; the
join restricts to corrected production rows. No DB1C rescan.

Universe: outcome-known rows only (n_min=min(n_nonstop,n_conn)>=10 and a
median fare gap), same-country beyonds only (beyond country == hidden
country, matching CLI default). Markets = origin->hidden with >=5
outcome-known distinct beyonds. Carrier selection: leading carrier per
beyond under each method (V1.1/V2-alpha via released skiplag.rank_rows /
experimental_adjustment; baselines pick best carrier row by that baseline
key, carrier-code tie-break). The outcome is the leading carrier's
historical median gap — never the best historical carrier. Hit = gap
<=-10% ($20 not applied). This is historical Hit@k, NOT live/manual
Hit@k and not a probability for today.

Concordance: continuous-gap pairwise concordance pooled over markets —
fraction of ranked beyond pairs (gap ties excluded from denominator)
where the higher-ranked beyond has the lower (better) median gap.
Unweighted by market size beyond pair count.
"""
import csv, gzip, hashlib, json, os, random, sys
from collections import defaultdict
BASE=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.dirname(BASE)
sys.path.insert(0,ROOT)
import skiplag

def load_universe():
    prod=skiplag.load_rows()
    country={r["iata"]:r["country"] for r in csv.DictReader(open(os.path.join(ROOT,"data","airports.csv"),newline=""))}
    sup={(r["origin"],r["hidden_city"],r["beyond"],r["carrier"]):r
         for r in csv.DictReader(open(os.path.join(BASE,"db1c_candidate_support_202609.csv")))}
    # leg2 frequency baseline from released routes file (departures_12mo)
    dep={}
    for r in csv.DictReader(open(os.path.join(ROOT,"data","routes_current.csv"),newline="")):
        try: dep[(r["carrier"],r["origin"],r["dest"])]=float(r.get("departures_12mo") or 0)
        except ValueError: pass
    rows=[]; joined=0
    for r in prod:
        s=sup.get((r["origin"],r["hidden_city"],r["beyond"],r["carrier"]))
        if s: joined+=1
        if country.get(r["beyond"])!=country.get(r["hidden_city"]): continue
        if not s or not s["gap_pct_oneway"]: continue
        nmin=min(int(s["n_nonstop_oneway"]),int(s["n_conn_oneway"]))
        if nmin<10: continue
        rows.append({**r,"gap":float(s["gap_pct_oneway"]),"n_min":nmin,
                     "dep2":dep.get((r["carrier"],r["hidden_city"],r["beyond"]),0)})
    markets=defaultdict(list)
    for r in rows: markets[(r["origin"],r["hidden_city"])].append(r)
    markets={k:v for k,v in markets.items() if len({r["beyond"] for r in v})>=5}
    return prod,joined,markets

def ranked_beyonds(rows,method):
    if method in ("v1_1_corrected","v2_alpha_experimental"):
        exp=method=="v2_alpha_experimental"
        out=[]
        for beyond,rs in skiplag.rank_rows(rows,exp):
            lead=sorted(rs,key=lambda r:(-(skiplag.base_score(r)+(skiplag.experimental_adjustment(r) if exp else 0)),r["carrier"]))[0]
            out.append(lead)
        return out
    key={"shortest_leg2":lambda r:float(r["leg2_km"]),
         "lowest_detour":lambda r:float(r["detour_ratio"]),
         "highest_leg2_frequency":lambda r:-float(r["dep2"] or 0)}[method]
    by={}
    for r in rows:
        b=r["beyond"]
        if b not in by or (key(r),r["carrier"])<(key(by[b]),by[b]["carrier"]): by[b]=r
    return sorted(by.values(),key=lambda r:(key(r),r["beyond"],r["carrier"]))

def main():
    prod,joined,markets=load_universe()
    manifest_path=os.path.join(ROOT,"data","manifest.json")
    manifest=json.load(open(manifest_path))
    out={"label":"retrospective descriptive, Sep 2026 DB1C preliminary extract; historical Hit@k, not live/manual Hit@k",
         "outcome":"leading-carrier historical median connecting fare gap <= -10% (n_min>=10, same carrier, same-country beyonds; $20 not applied)",
         "carrier_selection":"leading carrier per beyond under each method (released rank_rows/experimental_adjustment for V1.1/V2-alpha); never best historical carrier",
         "concordance":"continuous-gap pairwise concordance pooled over markets; gap ties excluded from denominator",
         "production_rows":len(prod),"support_joined_rows":joined,
         "support_snapshot_rows":119332,
         "manifest_sha256":hashlib.sha256(open(manifest_path,"rb").read()).hexdigest(),
         "manifest_parts":manifest["parts"],
         "markets":len(markets),"outcome_known_rows":sum(len(v) for v in markets.values()),
         "methods":{}}
    for name in ["v1_1_corrected","v2_alpha_experimental","shortest_leg2","lowest_detour","highest_leg2_frequency"]:
        hits={1:0,3:0,5:0}; best3=[]; conc=disc=tie=0
        for v in markets.values():
            ranked=ranked_beyonds(v,name)
            for k in hits: hits[k]+=any(r["gap"]<=-10 for r in ranked[:k])
            best3.append(min(r["gap"] for r in ranked[:3]))
            for i in range(len(ranked)):
                for j in range(i+1,len(ranked)):
                    if ranked[i]["gap"]==ranked[j]["gap"]: tie+=1
                    elif ranked[i]["gap"]<ranked[j]["gap"]: conc+=1
                    else: disc+=1
        m=len(markets)
        out["methods"][name]={"hit_at_1":round(hits[1]/m,4),"hit_at_3":round(hits[3]/m,4),
            "hit_at_5":round(hits[5]/m,4),"mean_best_gap_at_3_pct":round(sum(best3)/m,2),
            "pairwise_concordance":round(conc/(conc+disc),4) if conc+disc else None,
            "pairs":conc+disc,"gap_ties":tie}
    rng=random.Random(20261228); hits={1:0,3:0,5:0}; best3=[]; reps=200
    market_beyonds=[ranked_beyonds(v,"v1_1_corrected") for v in markets.values()]
    for _ in range(reps):
        for ranked0 in market_beyonds:
            ranked=ranked0[:]; rng.shuffle(ranked)
            for k in hits: hits[k]+=any(r["gap"]<=-10 for r in ranked[:k])
            best3.append(min(r["gap"] for r in ranked[:3]))
    m=len(markets)*reps
    out["methods"]["random_simulated"]={"hit_at_1":round(hits[1]/m,4),"hit_at_3":round(hits[3]/m,4),
        "hit_at_5":round(hits[5]/m,4),"mean_best_gap_at_3_pct":round(sum(best3)/m,2),
        "pairwise_concordance":0.5,"reps":reps}
    with open(os.path.join(BASE,"within_market_202609.json"),"w") as f: json.dump(out,f,indent=1)
    print(json.dumps({k:v for k,v in out.items() if k!="manifest_parts"},indent=1))

if __name__=="__main__": main()
