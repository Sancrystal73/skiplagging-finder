#!/usr/bin/env python3
"""Build structural hidden-city (skiplagging) candidate triples.

Method (no live prices): V1.1 corrected structural baseline. A hidden-city
ticket origin->dest->beyond may undercut origin->dest when dest is a carrier
hub / less competitive market while beyond is a competitive or leisure
market. This is a hypothesis scored from operated nonstop segments (BTS T-100,
trailing 12 months Oct 2025-Sep 2026; see data/routes_current.csv)
plus curated hub knowledge. Canada-Canada legs, which T-100 does not
cover, are retained from OpenFlights.
"""
import csv, gzip, hashlib, json, math, os
from collections import defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")

# Major US/Canada airports (IATA) to cover as origin/destination/beyond.
MAJOR = """ATL DFW DEN ORD LAX JFK SFO SEA LAS MCO EWR CLT PHX IAH MIA BOS MSP DTW FLL LGA BWI
SLC SAN DCA IAD TPA PDX STL AUS BNA MDW HOU DAL OAK SJC SMF MCI RDU SAT CMH IND PIT CVG
MKE CLE BDL PVD BUF ROC SYR ALB ORF RIC GSO CHS SAV JAX PBI RSW SRQ VPS PNS BHM JAN MEM
LIT OKC TUL ICT OMA DSM MSN GRB FAR BIS RAP BOI GEG PSC EUG RNO FAT PSP TUS ABQ ELP LBB
AMA MAF CRP HRL LRD BRO MSY BTR LFT SHV AEX BPT IAH
YYZ YVR YUL YYC YEG YOW YWG YQB YHZ YYT YLW YYJ YXE YQR YZF
ANC HNL OGG KOA LIH FAI JNU SJU STT""".split()
MAJOR = sorted(set(MAJOR))

# Curated hubs / fortress markets by carrier (2024-2026 network knowledge).
HUBS = {
 "AA": {"DFW","CLT","PHX","MIA","ORD","PHL","DCA","LAX","JFK","LGA","BOS","AUS"},
 "DL": {"ATL","DTW","MSP","SLC","LAX","SEA","JFK","LGA","BOS","CVG","RDU","AUS"},
 "UA": {"ORD","DEN","IAH","EWR","SFO","LAX","IAD","GUM"},
 "WN": {"DAL","HOU","MDW","BWI","DEN","LAS","PHX","ATL","BNA","STL","MCI","OAK","SAN","AUS","MCO","TPA","FLL"},
 "AS": {"SEA","PDX","ANC","LAX","SFO","SAN","SJC"},
 "B6": {"JFK","BOS","FLL","MCO","LAX","SJU"},
 "F9": {"DEN","LAS","MCO","PHX","ATL","DFW","CLE","PHL","TPA","MIA"},
 "AC": {"YYZ","YVR","YUL","YYC"},
 "WS": {"YYC","YYZ","YVR","YEG","YWG"},
 "PD": {"YTZ","YYZ","YOW","YUL","YHZ"},
 "HA": {"HNL","OGG"},
}
CARRIERS = set(HUBS)
# 2026 classification; Porter (PD) is NOT ULCC. LCC/ULCC presence features only.
LCC = {"WN","B6","AS"}; ULCC = {"F9"}
SNAPSHOT_LAST = "202609"  # latest T-100 month in routes_current.csv
REASON_CODES = {name: chr(65+i) for i, name in enumerate([
 "DEST_IS_CARRIER_HUB","DEST_LOW_COMPETITION","BEYOND_LEISURE_OR_BIG_MARKET",
 "BEYOND_HIGH_COMPETITION","LOW_DETOUR","SHORT_SECOND_LEG","FREQUENT_SECOND_LEG",
 "HUB_TO_HUB_PREMIUM","MODERATE_DETOUR","BEYOND_ALSO_HUB","STALE_LEG",
 "HIGH_DETOUR","LONG_SECOND_LEG","DEST_HIGH_COMPETITION","BEYOND_CAPTIVE"])}

# Leisure / low-cost-heavy markets where fares are structurally pressured down.
LEISURE = {"LAS","MCO","FLL","MIA","TPA","RSW","PBI","JAX","SAV","CHS","MSY","BNA","AUS",
 "DEN","PHX","TUS","SAN","LAX","SFO","OAK","SJC","PSP","RNO","SLC","BOI","PDX","SEA",
 "HNL","OGG","KOA","LIH","SJU","STT","YYZ","YVR","YUL","YYC","YOW","YHZ","YWG","YQB",
 "ATL","DFW","DAL","HOU","IAH","ORD","MDW","JFK","LGA","EWR","BOS","BWI","DCA","IAD",
 "DTW","MSP","STL","MCI","SAT","OKC","ABQ","ELP","SMF","FAT","GEG","YEG","YYJ","YLW"}

def load_airports():
    ap = {}
    path = os.path.join(DATA, "airports.csv")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                ap[row["iata"]] = {"name": row["name"], "city": row["city"],
                                    "country": row["country"],
                                    "lat": float(row["lat"]), "lon": float(row["lon"])}
        return ap
    with open(os.path.join(DATA,"airports.dat"), encoding="utf-8", errors="ignore") as f:
        for row in csv.reader(f):
            if len(row) < 8: continue
            iata = row[4].strip('"')
            if len(iata) != 3: continue
            try:
                lat, lon = float(row[6]), float(row[7])
            except ValueError:
                continue
            ap[iata] = {"name": row[1].strip('"'), "city": row[2].strip('"'),
                        "country": row[3].strip('"'), "lat": lat, "lon": lon}
    return ap

def haversine(a, b):
    R = 6371.0
    la1, lo1, la2, lo2 = map(math.radians, [a["lat"], a["lon"], b["lat"], b["lon"]])
    h = math.sin((la2-la1)/2)**2 + math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2
    return 2*R*math.asin(math.sqrt(h))

def freshness(last_month, source):
    """Recent/Stale/Unknown. OpenFlights/supplement have no reliable date."""
    if source != "t100" or not last_month or last_month == "0":
        return "unknown"
    return "stale" if last_month <= "202605" else "recent"

def hhi_from_shares(shares):
    """HHI from fractional shares; monopoly=1, k equal carriers=1/k."""
    return sum(v*v for v in shares)

def alt_normalized(alt):
    """Saturating normalization to [0,4): median alt~5.7 -> ~1.95.
    Raw min(4,alt) capped 66% of eligible rows, so it barely discriminated."""
    return 4*alt/(alt+6) if alt>0 else 0.0

def attribution_flagged(path=None):
    """T-100 records in groups sharing (origin,dest,departures,last_month)
    across >1 brand: possible regional-to-brand attribution duplication.
    Returns set of (carrier,origin,dest). Audit criterion only, not proof."""
    path = path or os.path.join(DATA,"routes_current.csv")
    groups={}
    if not os.path.exists(path): return set()
    with open(path,encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("source")!="t100": continue
            k=(r["origin"],r["dest"],r["departures_12mo"],r["last_month"])
            groups.setdefault(k,set()).add(r["carrier"])
    return {(c,o,d) for (o,d,dep,last),cs in groups.items() if len(cs)>1 for c in cs}

def passes_cutoff(score_raw, cutoff=35):
    return score_raw >= cutoff

def compute_alt_strength(o,h,b,carrier,net,out,dep,ap):
    """Rival-carrier alternative connections O->J->B, J != own hidden h."""
    d_ob=haversine(ap[o],ap[b]); total=0.0
    for k in CARRIERS:
        if k==carrier: continue
        best=0.0
        for j in out[k].get(o,()):
            if j in (b,h,o) or (j,b) not in net[k]: continue
            det=(haversine(ap[o],ap[j])+haversine(ap[j],ap[b]))/max(d_ob,1)
            if det>1.9: continue
            f=min(dep.get((k,o,j),0),dep.get((k,j,b),0))/365
            best=max(best,f*math.exp(-4*(det-1)))
        total+=best
    return round(total,4)

def load_routes(ap):
    # carrier -> set of (src,dst); airport -> carriers serving it;
    # info[(carrier,src,dst)] = (departures_12mo, last_month) when known
    net = defaultdict(set)
    serving = defaultdict(set)
    info = {}
    # Primary: BTS T-100 operated segments, trailing 12 months
    # (Oct 2025-Sep 2026, >=12 departures, scheduled passenger class),
    # regional operators mapped to marketing brands; Canada-Canada legs
    # retained from OpenFlights (T-100 covers only US-touching segments).
    path = os.path.join(DATA, "routes_current.csv")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                carrier, src, dst = row["carrier"], row["origin"], row["dest"]
                if carrier not in CARRIERS: continue
                if src not in ap or dst not in ap: continue
                net[carrier].add((src, dst))
                serving[src].add(carrier); serving[dst].add(carrier)
                try:
                    info[(carrier, src, dst)] = (int(row["departures_12mo"] or 0),
                                                  row["last_month"] or "", row.get("source") or "unknown")
                except (KeyError, ValueError):
                    pass
        return net, serving, info
    with open(os.path.join(DATA,"routes.dat"), encoding="utf-8", errors="ignore") as f:
        for row in csv.reader(f):
            if len(row) < 6: continue
            carrier, src, dst, stops = row[0], row[2], row[4], row[7] if len(row) > 7 else "0"
            if carrier not in CARRIERS: continue
            if src not in ap or dst not in ap: continue
            if stops not in ("0", ""): continue
            net[carrier].add((src, dst))
            serving[src].add(carrier); serving[dst].add(carrier)
    return net, serving, info

def main():
    ap = load_airports()
    net, serving, info = load_routes(ap)
    # Curated supplement (kept as belt-and-braces; most now also in T-100).
    SUPPLEMENT = [("AC","AUS","YYZ"),("AC","YYZ","AUS"),("AC","AUS","YVR"),("AC","DFW","YYZ"),
      ("AC","IAH","YYZ"),("AC","ORD","YYZ"),("AC","LAX","YYZ"),("AC","SFO","YYZ"),("AC","SEA","YVR"),
      ("AC","DEN","YYZ"),("AC","ATL","YYZ"),("AC","BOS","YYZ"),("AC","EWR","YYZ"),("AC","LGA","YYZ"),
      ("PD","YYZ","YOW"),("PD","YOW","YYZ"),("WS","YYZ","YOW"),("WS","AUS","YYC"),("WN","AUS","CMH"),("WN","CMH","AUS"),("DL","AUS","CMH"),("DL","CMH","AUS")]
    for c,s,d in SUPPLEMENT:
        if s in ap and d in ap:
            net[c].add((s,d))
            info.setdefault((c,s,d),(0,"","supplement"))
    # Known-ended routes that may still appear in trailing-12mo data (verified Dec 2026).
    REMOVED = [("AC","YYZ","JFK"),("AC","JFK","YYZ"),("AA","LAX","SJC"),("AA","SJC","LAX"),
      ("UA","LAX","SJC"),("UA","SJC","LAX")]
    for c,s,d in REMOVED:
        net[c].discard((s,d))
    # Southwest exited ORD and IAD entirely in June 2026 (trailing-12mo
    # T-100 still shows those segments).
    for s,d in list(net["WN"]):
        if s in ("ORD","IAD") or d in ("ORD","IAD"):
            net["WN"].discard((s,d))
    # Serving/competition counts derived AFTER supplements/removals (final network).
    serving = defaultdict(set)
    for c, routes in net.items():
        for s,d in routes:
            serving[s].add(c); serving[d].add(c)
    major = [c for c in MAJOR if c in ap]
    major_set=set(major)
    # Route-market stats from final network + departures (proxy: departures, not seats/pax).
    dep = {(c,s,d): info.get((c,s,d),(0,"","unknown"))[0] for c in CARRIERS for s,d in net[c]}
    def market(s,d):
        cs=[c for c in sorted(CARRIERS) if (s,d) in net[c]]
        total=sum(dep.get((c,s,d),0) for c in cs)
        shares={c:(dep.get((c,s,d),0)/total if total else 0) for c in cs}
        return {"n":len(cs),"dep":total,"hhi":round(hhi_from_shares(shares.values()),4) if total else "",
                "lcc_share":round(sum(v for c,v in shares.items() if c in LCC|ULCC),4) if total else "",
                "shares":shares}
    market_cache={}
    def mkt(s,d):
        if (s,d) not in market_cache: market_cache[(s,d)]=market(s,d)
        return market_cache[(s,d)]
    airport_dep=defaultdict(int); carrier_airport_dep=defaultdict(int)
    for (c,s,d),v in dep.items():
        airport_dep[s]+=v; carrier_airport_dep[(c,s)]+=v
    def dominance(c,a):
        return round(carrier_airport_dep[(c,a)]/airport_dep[a],4) if airport_dep[a] else ""
    # alternative-connection strength cache (rival carriers via other hubs)
    alt_cache={}
    def alt_strength(o,h,b,carrier):
        key=(o,h,b,carrier)
        if key not in alt_cache:
            alt_cache[key]=compute_alt_strength(o,h,b,carrier,net,out,dep,ap)
        return alt_cache[key]
    # destinations each carrier serves from an airport
    out = {c: defaultdict(set) for c in CARRIERS}
    into = {c: defaultdict(set) for c in CARRIERS}
    for c, routes in net.items():
        for s, d in routes:
            out[c][s].add(d); into[c][d].add(s)

    flagged = attribution_flagged()
    triples = []
    for carrier in sorted(CARRIERS):
        hubs = HUBS[carrier]
        for dest in major:
            origins = sorted(o for o in into[carrier].get(dest, ()) if o in major_set and o != dest)
            beyonds = sorted(b for b in out[carrier].get(dest, ()) if b in major_set and b != dest)
            if not origins or not beyonds: continue
            dest_is_hub = dest in hubs
            dest_carriers = len(serving[dest])
            for beyond in beyonds:
                if beyond == dest: continue
                beyond_carriers = len(serving[beyond])
                beyond_is_hub = beyond in hubs
                for origin in origins:
                    if origin == beyond: continue
                    d_od = haversine(ap[origin], ap[dest])
                    d_db = haversine(ap[dest], ap[beyond])
                    d_ob = haversine(ap[origin], ap[beyond])
                    if d_od < 250: continue  # too short to hide
                    detour = (d_od + d_db) / max(d_ob, 1.0)
                    if detour > 1.9: continue  # huge backtracking filter (heuristic, not proof)
                    score, reasons = 0.0, []
                    if dest_is_hub:
                        score += 34; reasons.append("DEST_IS_CARRIER_HUB")
                    # captive destination: few carriers relative to size
                    if dest_carriers <= 4:
                        score += 10; reasons.append("DEST_LOW_COMPETITION")
                    elif dest_carriers >= 9:
                        score -= 8; reasons.append("DEST_HIGH_COMPETITION")
                    if beyond in LEISURE:
                        score += 16; reasons.append("BEYOND_LEISURE_OR_BIG_MARKET")
                    if beyond_carriers >= 7:
                        score += 14; reasons.append("BEYOND_HIGH_COMPETITION")
                    elif beyond_carriers <= 3:
                        score -= 16; reasons.append("BEYOND_CAPTIVE")
                    if beyond_is_hub:
                        score -= 10; reasons.append("BEYOND_ALSO_HUB")
                    # geography: beyond roughly past dest = plausible connecting
                    # fare. Smooth curve (no cliff at an arbitrary ratio):
                    # +16 at detour<=1.05, +9 at 1.35, +2 at 1.6, -12 at 1.9.
                    if detour <= 1.05:
                        score += 16; reasons.append("LOW_DETOUR")
                    elif detour <= 1.35:
                        score += 16 - 7*(detour-1.05)/0.30
                        reasons.append("LOW_DETOUR" if detour <= 1.15 else "MODERATE_DETOUR")
                    elif detour <= 1.6:
                        score += 9 - 7*(detour-1.35)/0.25; reasons.append("MODERATE_DETOUR")
                    else:
                        score += 2 - 14*(detour-1.6)/0.30; reasons.append("HIGH_DETOUR")
                    # second leg: short = cheap add-on segment, decaying
                    # smoothly: +8 at <=500km, 0 at 1500km, -8 at >=3000km.
                    if d_db <= 500:
                        score += 8; reasons.append("SHORT_SECOND_LEG")
                    elif d_db <= 1500:
                        score += 8 - 8*(d_db-500)/1000
                        if d_db <= 700: reasons.append("SHORT_SECOND_LEG")
                    elif d_db <= 3000:
                        score -= 8*(d_db-1500)/1500
                        if d_db > 2500: reasons.append("LONG_SECOND_LEG")
                    else:
                        score -= 8; reasons.append("LONG_SECOND_LEG")
                    # frequency on dest->beyond: more departures = more fare
                    # buckets / connection options the carrier prices to fill.
                    # Log-scaled, capped +6 (~daily service and up).
                    dep2, last2, src2 = info.get((carrier, dest, beyond), (0, "", "unknown"))
                    dep1, last1, src1 = info.get((carrier, origin, dest), (0, "", "unknown"))
                    fresh1, fresh2 = freshness(last1,src1), freshness(last2,src2)
                    if dep2 > 0:
                        bonus = min(6.0, max(0.0, (math.log10(dep2)-1.5)*3))
                        score += bonus
                        if bonus >= 3: reasons.append("FREQUENT_SECOND_LEG")
                    # staleness: a leg not operated in the last 4 months of
                    # the window may have ended (seasonal routes included,
                    # hence a mild penalty, not removal).
                    if "stale" in (fresh1,fresh2):
                        score -= 6; reasons.append("STALE_LEG")
                    # hub-to-hub requires BOTH origin and hidden carrier hubs
                    if origin in hubs and dest_is_hub:
                        score += 6; reasons.append("HUB_TO_HUB_PREMIUM")
                    oh, ob, hb = mkt(origin,dest), mkt(origin,beyond), mkt(dest,beyond)
                    triples.append({
                        "origin": origin, "hidden_city": dest, "beyond": beyond,
                        "carrier": carrier, "score_raw": score, "score": round(score, 1),
                        "detour_ratio": round(detour, 2),
                        "leg1_km": int(d_od), "leg2_km": int(d_db),
                        "dest_carriers": dest_carriers, "beyond_carriers": beyond_carriers,
                        "reasons": ";".join(reasons),
                        "oh_carriers":oh["n"],"ob_carriers":ob["n"],"hb_carriers":hb["n"],
                        "oh_hhi":oh["hhi"],"ob_hhi":ob["hhi"],"hb_hhi":hb["hhi"],
                        "oh_share":round(oh["shares"].get(carrier,0),4) if oh["dep"] else "",
                        "ob_share":round(ob["shares"].get(carrier,0),4) if ob["dep"] else "",
                        "hb_share":round(hb["shares"].get(carrier,0),4) if hb["dep"] else "",
                        "lcc_oh":oh["lcc_share"],"lcc_ob":ob["lcc_share"],
                        "hidden_dom":dominance(carrier,dest),"beyond_dom":dominance(carrier,beyond),
                        "alt_strength":alt_strength(origin,dest,beyond,carrier),
                        "dep1":dep1,"dep2":dep2,"fresh1":fresh1,"fresh2":fresh2,
                        "src1":src1,"src2":src2,"excess_km":int(d_od+d_db-d_ob),
                        "ob_nonstop_exists":int(ob["n"]>0),
                        "ob_volume_unknown":int(ob["n"]>0 and not ob["dep"]),
                        "attr_flag":int((carrier,origin,dest) in flagged or (carrier,dest,beyond) in flagged),
                    })
    # dedupe keep best per (origin,dest,beyond,carrier)
    best = {}
    for t in triples:
        k = (t["origin"], t["hidden_city"], t["beyond"], t["carrier"])
        if k not in best or t["score_raw"] > best[k]["score_raw"]:
            best[k] = t
    eligible = sorted(best.values(), key=lambda t: (-t["score_raw"],t["origin"],t["hidden_city"],t["beyond"],t["carrier"]))
    # Full-precision cutoff: raw >=35 before any rounding; score is display only.
    triples = [t for t in eligible if passes_cutoff(t["score_raw"])]
    # Research feature matrix: ALL eligible pre-cutoff candidates (gzip, local/research).
    os.makedirs(os.path.join(BASE,"research"), exist_ok=True)
    feat_fields=list(eligible[0].keys()) if eligible else []
    with gzip.open(os.path.join(BASE,"research","features.csv.gz"),"wt",newline="") as f:
        w=csv.DictWriter(f,fieldnames=feat_fields); w.writeheader(); w.writerows(eligible)
    fields = ["origin","hidden_city","beyond","carrier","score","score_raw",
              "detour_ratio","leg1_km","leg2_km","reasons","oh_carriers","ob_carriers",
              "oh_hhi","ob_hhi","lcc_oh","lcc_ob","hidden_dom","alt_strength","fresh1","fresh2","src1","src2",
              "ob_nonstop_exists","ob_volume_unknown","attr_flag"]
    per = (len(triples) + 5) // 6
    pairs={(t["origin"],t["hidden_city"]) for t in triples}
    same=[t for t in triples if ap[t["beyond"]]["country"]==ap[t["hidden_city"]]["country"]]
    manifest={"snapshot_last_month":SNAPSHOT_LAST,"eligible_rows":len(eligible),
              "production_rows":len(triples),"production_pairs":len(pairs),
              "same_country_rows":len(same),
              "same_country_pairs":len({(t["origin"],t["hidden_city"]) for t in same}),
              "attr_flagged_rows":sum(t["attr_flag"] for t in triples),
              "cutoff_raw_score":35,"parts":[]}
    for i in range(6):
        part = triples[i*per:(i+1)*per]
        path=os.path.join(DATA, f"candidates_{i+1}.csv")
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            for t in part:
                row={**t, "reasons": "".join(REASON_CODES[r] for r in t["reasons"].split(";") if r)}
                for k in ("oh_hhi","ob_hhi","lcc_oh","lcc_ob","hidden_dom","alt_strength"):
                    if isinstance(row.get(k),(int,float)): row[k]=round(row[k],3)
                row["fresh1"]=row["fresh1"][0]; row["fresh2"]=row["fresh2"][0]
                row["src1"]={"t100":"t","openflights_ca":"o"}.get(row["src1"],"c")
                row["src2"]={"t100":"t","openflights_ca":"o"}.get(row["src2"],"c")
                w.writerow(row)
        manifest["parts"].append({"file":f"candidates_{i+1}.csv","rows":len(part),
            "sha256":hashlib.sha256(open(path,"rb").read()).hexdigest()})
    with open(os.path.join(DATA,"manifest.json"),"w") as f: json.dump(manifest,f,indent=1)
    print(f"airports covered: {len(major)}  eligible triples: {len(eligible)}  production triples: {len(triples)}")
    for o, d in [("AUS","YYZ"),("AUS","LAX"),("AUS","ORD"),("AUS","CMH"),("DFW","YYZ"),("AUS","DEN")]:
        rows = [t for t in triples if t["origin"]==o and t["hidden_city"]==d][:6]
        print(f"\n{o}->{d}:")
        for t in rows:
            print(f"  beyond {t['beyond']} on {t['carrier']} score {t['score']} detour {t['detour_ratio']} [{t['reasons']}]")
        if not rows: print("  (none)")

if __name__ == "__main__":
    main()
