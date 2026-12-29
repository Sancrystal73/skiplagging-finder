#!/usr/bin/env python3
"""DB1C pilot for skiplagging v2: empirical fare-gap feasibility, one month.

Source: official BTS Origin & Destination Survey (DB1C / O&D40, 40% sample).
Download pages (Sep 2026 = latest as of Dec 2026, released 15 Dec 2026):
  https://www.bts.gov/topics/airlines-and-airports/origin-and-destination-survey-data-{ticket,market,coupon,segment}
Those pages link to Azure blobs:
  https://ostrapeispubdownloadprod.blob.core.windows.net/ostrapeis-pub-download-prod/ond40/products/db1c_public/DB1C.<TABLE>.202609.15DEC2026.zip
Each outer zip contains THREE copies of the same table (.asc.zip, .csv.zip,
.parquet). Downloading the whole outer zip wastes ~3x bandwidth, so this
script range-downloads ONLY the .csv.zip entry (located via the zip central
directory, fetched with HTTP Range) and verifies its CRC32. Raw files land in
research/raw/ (gitignored; never commit them).

Extracts (US airports in build_candidates.MAJOR minus Canada; SJU/STT kept):
  PRIMARY (preliminary until rerun with coupon eligibility below):
    one-way (RoundTrip=0) 1-coupon O->H and 2-coupon O->H->B, same marketing
    carrier, valid TotalAmount, no repeated airport. Coupon pass flags
    ineligible itineraries: Viapoint, Trip_Break/Trip_Break_Provisional,
    surface/other CouponType, invalid or >24h dwell on the connecting
    coupon, multiple MktIDs (not one O->B market), duplicate/out-of-range
    SeqNum. Ordered-coupon path equality vs Ticket AirportGroupString is
    NOT yet verified, so results remain preliminary.
  SENSITIVITY (Market file alone; AirportGroup gives directional path):
    directional 1-coupon O->H and 2-coupon O->H->B markets from ANY ticket
    (incl. round-trip halves) using DOT-prorated MktAmount, SegmentViaGroup
    empty. Larger n, but prorated fare != purchasable one-way fare.

Support per candidate triple (O,H,B,carrier) from data/candidates_*.csv:
  n = min(n_conn, n_nonstop); buckets >=100 / 30-99 / 10-29 / 1-9 / 0.
Fare gap per candidate: median(conn) - median(nonstop), $ and %.

Stdlib only. Usage:
  python3 db1c_pilot.py [--month 202609] [--release 15DEC2026]
      [--candidates-dir ../data] [--skip-download] [--skip-market]
      [--workers 8] [--out db1c_pilot_results.json]
Outputs: JSON results + db1c_candidate_support_<month>.csv.gz next to script.
"""
import argparse, collections, csv, glob, gzip, hashlib, io, json, math, os
import resource, struct, sys, threading, time, urllib.request, zipfile, zlib
from array import array
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(BASE)
RAW = os.path.join(BASE, "raw")
BLOB = ("https://ostrapeispubdownloadprod.blob.core.windows.net/"
        "ostrapeis-pub-download-prod/ond40/products/db1c_public/")
TABLES = ("TICKET", "MARKET", "COUPON", "SEGMENT")
CANADA = {"YYZ","YVR","YUL","YYC","YEG","YOW","YWG","YQB","YHZ","YYT",
          "YLW","YYJ","YXE","YQR","YZF"}
WINDOWS = ("21AP", "2290", "91UP")  # 0-21d, 22-90d, 91+d before travel
EXAMPLES = [("AUS","LAX","SFO"), ("AUS","ORD","DTW"), ("AUS","DEN","SLC"),
            ("AUS","CMH","DCA"), ("AUS","CMH","BWI"), ("AUS","DFW","STL"),
            ("AUS","YYZ","YOW")]

def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)

def major_us():
    sys.path.insert(0, REPO)
    import build_candidates
    major = list(build_candidates.MAJOR)
    return major, {c for c in major if c not in CANADA}

# ---------- download: range-extract .csv.zip entry from outer zip ----------
def http_range(url, a, b):
    req = urllib.request.Request(url, headers={
        "Range": f"bytes={a}-{b}", "User-Agent": "Mozilla/5.0 db1c-pilot"})
    with urllib.request.urlopen(req, timeout=120) as r:
        assert r.status == 206, (url, r.status)
        return r.read()

def http_head(url):
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": "Mozilla/5.0 db1c-pilot"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return int(r.headers["Content-Length"]), r.headers.get("Last-Modified")

def outer_entries(url, total):
    tail_n = min(total, 262144)
    tail = http_range(url, total - tail_n, total - 1)
    i = tail.rfind(b"PK\x05\x06")
    assert i >= 0, "no EOCD (zip64 outer?)"
    cdsize, cdoff = struct.unpack("<II", tail[i+12:i+20])
    cd = tail[cdoff-(total-tail_n):cdoff-(total-tail_n)+cdsize] \
        if cdoff >= total - tail_n else http_range(url, cdoff, cdoff+cdsize-1)
    entries, off = [], 0
    while off < len(cd):
        assert cd[off:off+4] == b"PK\x01\x02"
        f = struct.unpack("<HHHHHHIIIHHHHHII", cd[off+4:off+46])
        nlen, elen, clen = f[9], f[10], f[11]
        entries.append({"name": cd[off+46:off+46+nlen].decode(),
                        "method": f[3], "crc": f[6], "csize": f[7],
                        "usize": f[8], "local_off": f[15]})
        off += 46 + nlen + elen + clen
    return entries

def download_csv_entry(table, month, release, workers):
    """Range-download only the .csv.zip entry; verify size + CRC32."""
    fname = f"DB1C.{table}.{month}.{release}.csv.zip"
    dest = os.path.join(RAW, fname)
    url = BLOB + f"DB1C.{table}.{month}.{release}.zip"
    total, modified = http_head(url)
    entries = outer_entries(url, total)
    info = {"table": table, "url": url, "outer_zip_bytes": total,
            "last_modified": modified, "entries": entries}
    ent = next(e for e in entries if e["name"].endswith(".csv.zip"))
    info["csv_entry"] = ent
    if os.path.exists(dest) and os.path.getsize(dest) == ent["usize"]:
        log(table, "already downloaded", dest)
        info["download_seconds"] = 0.0
        return dest, info
    # local header -> data start
    lh = http_range(url, ent["local_off"], ent["local_off"] + 4095)
    assert lh[:4] == b"PK\x03\x04"
    nlen, elen = struct.unpack("<HH", lh[26:30])
    data_start = ent["local_off"] + 30 + nlen + elen
    csize = ent["csize"]
    log(f"{table}: outer {total/1e6:.0f}MB, csv.zip entry "
        f"{csize/1e6:.0f}MB compressed -> {ent['usize']/1e6:.0f}MB")
    t0 = time.time()
    chunk = 16 * 1024 * 1024
    spans = [(s, min(s+chunk, csize)-1) for s in range(0, csize, chunk)]
    comp_path = dest + ".entrypart"
    with open(comp_path, "wb") as f:
        f.truncate(csize)
    lock = threading.Lock(); done = [0]
    def fetch(span):
        a, b = span
        data = http_range(url, data_start+a, data_start+b)
        assert len(data) == b-a+1
        with open(comp_path, "r+b") as f:
            f.seek(a); f.write(data)
        with lock:
            done[0] += len(data)
            if done[0] % (100*1024*1024) < chunk:
                log(f"  {table} {done[0]/1e6:.0f}/{csize/1e6:.0f}MB "
                    f"{done[0]/(time.time()-t0)/1e6:.1f}MB/s")
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(fetch, spans))
    # inflate entry -> inner .csv.zip, verify CRC
    crc = 0; written = 0
    d = zlib.decompressobj(-15) if ent["method"] == 8 else None
    with open(comp_path, "rb") as fin, open(dest + ".tmp", "wb") as fout:
        while True:
            blk = fin.read(8*1024*1024)
            if not blk: break
            out = d.decompress(blk) if d else blk
            crc = zlib.crc32(out, crc); written += len(out); fout.write(out)
        if d:
            out = d.flush(); crc = zlib.crc32(out, crc)
            written += len(out); fout.write(out)
    os.remove(comp_path)
    assert written == ent["usize"], (written, ent["usize"])
    assert (crc & 0xffffffff) == ent["crc"], (hex(crc & 0xffffffff), hex(ent["crc"]))
    os.replace(dest + ".tmp", dest)
    info["download_seconds"] = round(time.time()-t0, 1)
    log(f"{table}: done {written/1e6:.0f}MB in {info['download_seconds']}s "
        f"({csize/info['download_seconds']/1e6:.1f}MB/s wire), CRC ok")
    return dest, info

def open_csv(path):
    """Yield (header list, row iterator of list[str]) from inner csv.zip."""
    z = zipfile.ZipFile(path)
    names = z.namelist()
    assert len(names) == 1, names
    inner = z.getinfo(names[0])
    raw = z.open(names[0])
    def rows():
        header = None
        for line in raw:
            parts = line.rstrip(b"\r\n").split(b",")
            if header is None:
                header = [p.decode() for p in parts]
                yield header
                continue
            yield [p.decode("utf-8", "replace") for p in parts]
    return {"inner_name": names[0], "inner_csv_bytes": inner.file_size,
            "inner_csv_csize": inner.compress_size}, rows()

# ---------- helpers ----------
def quantile(sorted_vals, q):
    if not sorted_vals: return None
    if len(sorted_vals) == 1: return sorted_vals[0]
    pos = q * (len(sorted_vals)-1)
    lo = int(math.floor(pos)); hi = min(lo+1, len(sorted_vals)-1)
    return sorted_vals[lo] + (sorted_vals[hi]-sorted_vals[lo]) * (pos-lo)

def median(vals):
    return quantile(sorted(vals), 0.5) if vals else None

def fare_stats(arr):
    if not arr: return {"n": 0}
    s = sorted(arr)
    return {"n": len(s), "median": round(quantile(s, .5), 2),
            "p25": round(quantile(s, .25), 2), "p75": round(quantile(s, .75), 2),
            "mean": round(sum(s)/len(s), 2)}

def valid_fare(s):
    try: v = float(s)
    except (TypeError, ValueError): return None, "null_or_unparseable"
    if v <= 0: return None, "zero_or_negative"
    if v > 10000: return None, "over_10000"
    return v, None

def buckets(ns):
    out = {">=100": 0, "30-99": 0, "10-29": 0, "1-9": 0, "0": 0}
    for n in ns:
        out[">=100" if n >= 100 else "30-99" if n >= 30 else
            "10-29" if n >= 10 else "1-9" if n >= 1 else "0"] += 1
    return out

def spearman(xs, ys):
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i]); r = [0]*len(v)
        i = 0
        while i < len(v):
            j = i
            while j+1 < len(v) and v[order[j+1]] == v[order[i]]: j += 1
            for k in range(i, j+1): r[order[k]] = (i+j)/2
            i = j+1
        return r
    rx, ry = ranks(xs), ranks(ys); n = len(xs)
    mx, my = sum(rx)/n, sum(ry)/n
    num = sum((a-mx)*(b-my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a-mx)**2 for a in rx) * sum((b-my)**2 for b in ry))
    return round(num/den, 3) if den else None

class FareStore:
    """key -> (array('f') fares, bytearray window codes 0/1/2, 3=missing)"""
    def __init__(self): self.d = {}
    def add(self, key, fare, window):
        e = self.d.get(key)
        if e is None: e = self.d[key] = (array("f"), bytearray())
        e[0].append(fare)
        e[1].append(WINDOWS.index(window) if window in WINDOWS else 3)
    def get(self, key):
        e = self.d.get(key)
        return e[0] if e else array("f")
    def window_medians(self, key):
        e = self.d.get(key); out = {}
        if not e: return out
        for wi, w in enumerate(WINDOWS):
            vals = [f for f, c in zip(e[0], e[1]) if c == wi]
            if vals: out[w] = {"n": len(vals), "median": round(median(vals), 2)}
        return out

def coupon_bad(r, idx):
    """Per-coupon directional-eligibility failures (testable)."""
    bad=[]
    via=r[idx["Viapoint"]]
    if via and via.lower()!="null": bad.append("via")
    # Sep 2026 values: Trip_Break X (19.15M) or blank (5.38M);
    # Trip_Break_Provisional X/blank likewise. X marks a trip break.
    for f in ("Trip_Break","Trip_Break_Provisional"):
        if r[idx[f]] not in ("","Null","null"): bad.append(f.lower())
    # CouponType Sep 2026: A (24.35M), D (187k), blank/E rare. A is the
    # ordinary flown coupon; non-A flagged pending codebook confirmation
    # (surface/other must not count as flown legs).
    if r[idx["CouponType"]] not in ("A",""): bad.append("coupon_type")
    if r[idx["SeqNum"]] in ("1","1.00"):
        dwell=r[idx["DwellTime"]]
        if dwell not in ("","Null","null"):
            try:
                dv=float(dwell)
                if dv<0 or dv>1440: bad.append("dwell")
            except ValueError:
                bad.append("dwell")
    return bad

# ---------- passes ----------
def ticket_pass(path, us_major, exclude_itins=None, collect_itins=False):
    """Primary extract. Returns stats + FareStores (nonstop, conn)."""
    meta, rows = open_csv(path)
    header = next(rows); idx = {c: i for i, c in enumerate(header)}
    st = {"file": meta, "header": header, "rows": 0, "bad_field_count": 0,
          "coupons_dist": collections.Counter(), "roundtrip": collections.Counter(),
          "window_all": collections.Counter(), "fare_invalid_all": collections.Counter(),
          "dollar_cred": collections.Counter(), "passengers": collections.Counter(),
          "origin_country": collections.Counter(), "itin_geo": collections.Counter(),
          "mkt_group_multi": 0, "path_len_mismatch": 0, "excluded_via": 0,
          "eligible": collections.Counter(), "reject": collections.Counter(),
          "window_eligible": collections.Counter(),
          "carrier_eligible": collections.Counter(),
          "schfl_month_eligible": collections.Counter()}
    nonstop, conn = FareStore(), FareStore()
    itins = set() if collect_itins else None
    t0 = time.time()
    for r in rows:
        st["rows"] += 1
        if len(r) != len(header):
            st["bad_field_count"] += 1; continue
        coupons = r[idx["Coupons"]]
        st["coupons_dist"][coupons] += 1
        st["roundtrip"][r[idx["RoundTrip"]]] += 1
        st["window_all"][r[idx["PurchaseWindowGroup"]] or "(null)"] += 1
        st["dollar_cred"][r[idx["DollarCred"]] or "(null)"] += 1
        st["passengers"][r[idx["Passengers"]]] += 1
        st["origin_country"][r[idx["OriginCountry"]]] += 1
        st["itin_geo"][r[idx["ItinGeoType"]]] += 1
        fare, bad = valid_fare(r[idx["TotalAmount"]])
        if bad: st["fare_invalid_all"][bad] += 1
        if coupons not in ("1", "2"):
            st["reject"]["coupons_not_1_or_2"] += 1; continue
        if r[idx["RoundTrip"]] not in ("0", "0.00"):
            st["reject"]["not_one_way"] += 1; continue
        path_codes = r[idx["AirportGroupString"]].split(":")
        if len(path_codes) != int(coupons) + 1:
            st["path_len_mismatch"] += 1
            st["reject"]["path_len_mismatch"] += 1; continue
        if any(c not in us_major for c in path_codes):
            st["reject"]["airport_not_us_major"] += 1; continue
        if len(set(path_codes)) != len(path_codes):
            st["reject"]["repeated_airport"] += 1; continue
        carriers = r[idx["MktCarrierGroupString"]].split(":")
        if len(carriers) > 1: st["mkt_group_multi"] += 1
        if len(set(carriers)) != 1 or not carriers[0] or carriers[0] == "99":
            st["reject"]["marketing_carrier_not_single"] += 1; continue
        carrier = carriers[0]
        if fare is None:
            st["reject"][f"fare_{bad}"] += 1; continue
        itin = r[idx["ItinID"]]
        if exclude_itins is not None and itin in exclude_itins:
            st["excluded_via"] += 1; continue
        kind = "nonstop" if coupons == "1" else "conn"
        st["eligible"][kind] += 1
        st["window_eligible"][r[idx["PurchaseWindowGroup"]] or "(null)"] += 1
        st["carrier_eligible"][carrier] += 1
        st["schfl_month_eligible"][r[idx["SchFlYear"]] + "-" + r[idx["SchFlMonth"]]] += 1
        if itins is not None: itins.add(itin)
        store = nonstop if kind == "nonstop" else conn
        key = (path_codes[0], path_codes[1], carrier) if kind == "nonstop" \
            else (path_codes[0], path_codes[1], path_codes[2], carrier)
        store.add(key, fare, r[idx["PurchaseWindowGroup"]])
    st["seconds"] = round(time.time()-t0, 1)
    for k in list(st):
        if isinstance(st[k], collections.Counter):
            st[k] = dict(st[k].most_common(40))
    return st, nonstop, conn, itins

def coupon_pass(path, eligible_itins):
    meta, rows = open_csv(path)
    header = next(rows); idx = {c: i for i, c in enumerate(header)}
    st = {"file": meta, "header": header, "rows": 0, "bad_field_count": 0,
          "via_nonempty": 0, "via_values": collections.Counter(),
          "via_by_mkt_carrier": collections.Counter(),
          "coupons_by_mkt_carrier": collections.Counter(),
          "mkt_carrier": collections.Counter(), "op_carrier": collections.Counter(),
          "op_by_mkt": collections.defaultdict(collections.Counter),
          "trip_break": collections.Counter(), "coupon_type": collections.Counter(),
          "origin_country": collections.Counter(), "dest_country": collections.Counter(),
          "dwell": collections.Counter(), "gateway": collections.Counter(),
          "eligible_coupon_rows": 0, "eligible_via_coupon_rows": 0}
    via_itins = set(); bad_itins=set(); mkt_by_itin={}; seq_mask={}
    bad_reasons=collections.Counter(); t0 = time.time()
    for r in rows:
        st["rows"] += 1
        if len(r) != len(header):
            st["bad_field_count"] += 1; continue
        mkt, op = r[idx["MktCarrier"]], r[idx["OpCarrier"]]
        st["mkt_carrier"][mkt] += 1; st["op_carrier"][op] += 1
        if mkt in ("AA","DL","UA","WN","AS","B6","F9","HA","AC","WS","PD"):
            st["op_by_mkt"][mkt][op] += 1
        st["coupons_by_mkt_carrier"][mkt] += 1
        via = r[idx["Viapoint"]]
        if via and via.lower() != "null":
            st["via_nonempty"] += 1
            st["via_by_mkt_carrier"][mkt] += 1
            if len(st["via_values"]) < 20: st["via_values"][via] += 1
        st["trip_break"][r[idx["Trip_Break"]] or "(blank)"] += 1
        st["coupon_type"][r[idx["CouponType"]]] += 1
        st["origin_country"][r[idx["OriginCountry"]]] += 1
        st["dest_country"][r[idx["DestCountry"]]] += 1
        st["gateway"][r[idx["Gateway"]]] += 1
        dwell = r[idx["DwellTime"]]
        if dwell in ("", "9999", "-1", "B"): st["dwell"][dwell or "(null)"] += 1
        else:
            try:
                dv = float(dwell)
                st["dwell"]["<=60" if dv <= 60 else "61-180" if dv <= 180 else
                            "181-360" if dv <= 360 else "361-1440" if dv <= 1440
                            else ">1440"] += 1
            except ValueError: st["dwell"]["other"] += 1
        if r[idx["ItinID"]] in eligible_itins:
            st["eligible_coupon_rows"] += 1
            itin=r[idx["ItinID"]]
            if via and via.lower() != "null":
                st["eligible_via_coupon_rows"] += 1
                via_itins.add(itin)
            for reason in coupon_bad(r, idx):
                bad_reasons[reason]+=1; bad_itins.add(itin)
            prev=mkt_by_itin.setdefault(itin, r[idx["MktID"]])
            if prev != r[idx["MktID"]]:
                bad_reasons["multiple_markets"]+=1; bad_itins.add(itin)
            try: seq=int(float(r[idx["SeqNum"]]))
            except ValueError: seq=0
            if seq not in (1,2) or seq_mask.get(itin,0) & (1<<seq):
                bad_reasons["seq"]+=1; bad_itins.add(itin)
            seq_mask[itin]=seq_mask.get(itin,0)|(1<<seq)
    st["seconds"] = round(time.time()-t0, 1)
    st["eligible_via_itins"] = len(via_itins)
    st["eligible_bad_itins"] = len(bad_itins)
    st["eligible_bad_reasons"] = dict(bad_reasons)
    via_itins = via_itins | bad_itins  # caller excludes all ineligible
    st["op_by_mkt"] = {k: dict(v.most_common(12)) for k, v in st["op_by_mkt"].items()}
    for k in list(st):
        if isinstance(st[k], collections.Counter):
            st[k] = dict(st[k].most_common(40))
    return st, via_itins

def market_pass(path, us_major):
    meta, rows = open_csv(path)
    header = next(rows); idx = {c: i for i, c in enumerate(header)}
    st = {"file": meta, "header": header, "rows": 0, "bad_field_count": 0,
          "mkt_coupons": collections.Counter(), "window_all": collections.Counter(),
          "fare_invalid_all": collections.Counter(),
          "mkt_carrier": collections.Counter(), "nonstop_flag": collections.Counter(),
          "segment_via": collections.Counter(), "dwell_group": collections.Counter(),
          "origin_country": collections.Counter(), "path_len_mismatch": 0,
          "eligible": collections.Counter(), "reject": collections.Counter(),
          "window_eligible": collections.Counter(),
          "carrier_eligible": collections.Counter()}
    nonstop, conn = FareStore(), FareStore(); t0 = time.time()
    for r in rows:
        st["rows"] += 1
        if len(r) != len(header):
            st["bad_field_count"] += 1; continue
        mc = r[idx["MktCoupons"]]
        st["mkt_coupons"][mc] += 1
        st["window_all"][r[idx["PurchaseWindowGroup"]] or "(null)"] += 1
        st["mkt_carrier"][r[idx["MktCarrier"]]] += 1
        st["nonstop_flag"][r[idx["Nonstop"]]] += 1
        via = r[idx["SegmentViaGroup"]]
        st["segment_via"]["(null)" if via in ("", "Null", "null") else "via"] += 1
        st["dwell_group"][r[idx["DwellTimeGroup"]] or "(null)"] += 1
        st["origin_country"][r[idx["OriginCountry"]]] += 1
        fare, bad = valid_fare(r[idx["MktAmount"]])
        if bad: st["fare_invalid_all"][bad] += 1
        if mc not in ("1", "2"):
            st["reject"]["mkt_coupons_not_1_or_2"] += 1; continue
        path_codes = r[idx["AirportGroup"]].split(":")
        if len(path_codes) != int(mc) + 1:
            st["path_len_mismatch"] += 1; st["reject"]["path_len_mismatch"] += 1; continue
        if any(c not in us_major for c in path_codes):
            st["reject"]["airport_not_us_major"] += 1; continue
        if len(set(path_codes)) != len(path_codes):
            st["reject"]["repeated_airport"] += 1; continue
        carrier = r[idx["MktCarrier"]]
        if not carrier or carrier == "99" or r[idx["MktCarrierChange"]] not in ("0", "0.00", ""):
            st["reject"]["marketing_carrier_not_single"] += 1; continue
        if via not in ("", "Null", "null"):
            st["reject"]["via_point"] += 1; continue
        if fare is None:
            st["reject"][f"fare_{bad}"] += 1; continue
        kind = "nonstop" if mc == "1" else "conn"
        st["eligible"][kind] += 1
        st["window_eligible"][r[idx["PurchaseWindowGroup"]] or "(null)"] += 1
        st["carrier_eligible"][carrier] += 1
        key = (path_codes[0], path_codes[1], carrier) if kind == "nonstop" \
            else (path_codes[0], path_codes[1], path_codes[2], carrier)
        (nonstop if kind == "nonstop" else conn).add(
            key, fare, r[idx["PurchaseWindowGroup"]])
    st["seconds"] = round(time.time()-t0, 1)
    for k in list(st):
        if isinstance(st[k], collections.Counter):
            st[k] = dict(st[k].most_common(40))
    return st, nonstop, conn

def segment_pass(path):
    meta, rows = open_csv(path)
    header = next(rows); idx = {c: i for i, c in enumerate(header)}
    st = {"file": meta, "header": header, "rows": 0, "bad_field_count": 0,
          "mkt_carrier": collections.Counter(), "origin_country": collections.Counter(),
          "dest_country": collections.Counter(), "itins": set(), "coupons": set()}
    t0 = time.time()
    for r in rows:
        st["rows"] += 1
        if len(r) != len(header):
            st["bad_field_count"] += 1; continue
        st["mkt_carrier"][r[idx["MktCarrier"]]] += 1
        st["origin_country"][r[idx["OriginCountry"]]] += 1
        st["dest_country"][r[idx["DestCountry"]]] += 1
        st["itins"].add(r[idx["ItinID"]])
        st["coupons"].add((r[idx["ItinID"]], r[idx["SeqNum"]]))
    st["distinct_itins"] = len(st.pop("itins"))
    st["distinct_coupons"] = len(st.pop("coupons"))
    st["seconds"] = round(time.time()-t0, 1)
    for k in list(st):
        if isinstance(st[k], collections.Counter):
            st[k] = dict(st[k].most_common(40))
    return st

# ---------- candidate join ----------
def load_candidates(cdir):
    paths = sorted(glob.glob(os.path.join(cdir, "candidates_*.csv")))
    assert paths, f"no candidates_*.csv in {cdir}"
    rows, hashes = [], {}
    for p in paths:
        hashes[os.path.basename(p)] = hashlib.sha256(open(p, "rb").read()).hexdigest()
        with open(p, newline="") as f:
            rows += list(csv.DictReader(f))
    return rows, hashes

def support_report(cands, nonstop, conn, label):
    recs = []
    for c in cands:
        o, h, b, car = c["origin"], c["hidden_city"], c["beyond"], c["carrier"]
        ns = nonstop.get((o, h, car)); nc = conn.get((o, h, b, car))
        rec = {**c, "n_nonstop": len(ns), "n_conn": len(nc),
               "n_min": min(len(ns), len(nc)),
               "median_nonstop": median(ns), "median_conn": median(nc)}
        if rec["median_nonstop"] and rec["median_conn"]:
            rec["gap_usd"] = rec["median_conn"] - rec["median_nonstop"]
            rec["gap_pct"] = 100 * rec["gap_usd"] / rec["median_nonstop"]
        recs.append(rec)
    us = [r for r in recs if not ({r["origin"], r["hidden_city"], r["beyond"]} & CANADA)]
    rep = {"label": label, "candidates_total": len(recs), "candidates_us_only": len(us),
           "support_min_all": buckets([r["n_min"] for r in recs]),
           "support_min_us": buckets([r["n_min"] for r in us]),
           "support_conn_us": buckets([r["n_conn"] for r in us]),
           "support_nonstop_us": buckets([r["n_nonstop"] for r in us])}
    by_carrier = {}
    for car in sorted({r["carrier"] for r in recs}):
        sub = [r for r in us if r["carrier"] == car]
        by_carrier[car] = {"us_candidates": len(sub),
                           "support_min": buckets([r["n_min"] for r in sub])}
    rep["by_carrier_us"] = by_carrier
    for thresh in (10, 30, 100):
        sub = [r for r in us if r["n_min"] >= thresh]
        gaps = sorted(r["gap_pct"] for r in sub)
        rep[f"gap_pct_n>={thresh}"] = {
            "candidates": len(sub),
            "quantiles": {q: (round(quantile(gaps, float(q)), 1) if gaps else None)
                          for q in ("0.1", "0.25", "0.5", "0.75", "0.9")},
            "share_cheaper": round(sum(g < 0 for g in gaps)/len(gaps), 3) if gaps else None,
            "share_10pct_cheaper": round(sum(g <= -10 for g in gaps)/len(gaps), 3) if gaps else None,
            "share_20pct_cheaper": round(sum(g <= -20 for g in gaps)/len(gaps), 3) if gaps else None,
            "spearman_score_vs_gap_pct": spearman(
                [float(r["score"]) for r in sub], [r["gap_pct"] for r in sub]) if len(sub) > 2 else None}
    # median gap by score band (n>=30)
    bands = {}
    for lo, hi in [(35, 55), (55, 65), (65, 75), (75, 85), (85, 95), (95, 200)]:
        sub = [r for r in us if r["n_min"] >= 30 and lo <= float(r["score"]) < hi]
        if sub:
            bands[f"{lo}-{hi}"] = {"candidates": len(sub),
                "median_gap_pct": round(median([r["gap_pct"] for r in sub]), 1),
                "share_cheaper": round(sum(r["gap_pct"] < 0 for r in sub)/len(sub), 3)}
    rep["gap_by_score_band_n>=30"] = bands
    # purchase-window-stratified gap: per candidate, window median gap where
    # both sides have >=10 in that window (candidates with overall n>=30)
    win_gap = {}
    for w in WINDOWS:
        gaps = []
        for r in us:
            if r["n_min"] < 30: continue
            wn = nonstop.window_medians((r["origin"], r["hidden_city"], r["carrier"])).get(w)
            wc = conn.window_medians((r["origin"], r["hidden_city"], r["beyond"],
                                      r["carrier"])).get(w)
            if wn and wc and wn["n"] >= 10 and wc["n"] >= 10:
                gaps.append(100*(wc["median"]-wn["median"])/wn["median"])
        gaps.sort()
        win_gap[w] = {"candidates": len(gaps),
                      "median_gap_pct": round(quantile(gaps, .5), 1) if gaps else None,
                      "p25": round(quantile(gaps, .25), 1) if gaps else None,
                      "p75": round(quantile(gaps, .75), 1) if gaps else None,
                      "share_cheaper": round(sum(g < 0 for g in gaps)/len(gaps), 3)
                      if gaps else None}
    rep["gap_by_purchase_window"] = win_gap
    # pooled-months projection: deterministic scaling of 1-month n
    rep["support_projection_us"] = {
        f"{k}mo": buckets([r["n_min"]*k for r in us]) for k in (3, 6, 12)}
    examples = {}
    for o, h, b in EXAMPLES:
        rows = []
        for r in recs:
            if (r["origin"], r["hidden_city"], r["beyond"]) == (o, h, b):
                rows.append({"carrier": r["carrier"], "score": float(r["score"]),
                    "n_nonstop": r["n_nonstop"], "median_nonstop":
                        round(r["median_nonstop"], 2) if r["median_nonstop"] else None,
                    "n_conn": r["n_conn"], "median_conn":
                        round(r["median_conn"], 2) if r["median_conn"] else None,
                    "gap_pct": round(r["gap_pct"], 1) if "gap_pct" in r else None,
                    "window_nonstop": nonstop.window_medians((o, h, r["carrier"])),
                    "window_conn": conn.window_medians((o, h, b, r["carrier"]))})
        examples[f"{o}->{h}->{b}"] = rows
    rep["examples"] = examples
    top = sorted([r for r in us if r["n_min"] >= 100], key=lambda r: r["gap_pct"])[:15]
    rep["cheapest_n>=100"] = [
        {"route": f"{r['origin']}->{r['hidden_city']}->{r['beyond']}",
         "carrier": r["carrier"], "score": float(r["score"]),
         "n_nonstop": r["n_nonstop"], "median_nonstop": round(r["median_nonstop"], 2),
         "n_conn": r["n_conn"], "median_conn": round(r["median_conn"], 2),
         "gap_pct": round(r["gap_pct"], 1)} for r in top]
    return rep, recs

def canada_check(paths, major, cands):
    """Does DB1C contain Canada at all? Counts + candidate support if MAJOR
    Canada airports were included (directional market + one-way ticket)."""
    major_set = set(major)
    out = {}
    # Market: directional, any MAJOR airport (incl Canada)
    meta, rows = open_csv(paths["MARKET"]); header = next(rows)
    idx = {c: i for i, c in enumerate(header)}
    st = {"rows": 0, "country_pair": collections.Counter(),
          "canada_major_rows": 0, "canada_carrier": collections.Counter()}
    m_nonstop, m_conn = FareStore(), FareStore()
    for r in rows:
        if len(r) != len(header): continue
        st["rows"] += 1
        st["country_pair"][r[idx["OriginCountry"]] + "->" + r[idx["DestCountry"]]] += 1
        codes = r[idx["AirportGroup"]].split(":")
        if set(codes) & CANADA:
            st["canada_major_rows"] += 1
            st["canada_carrier"][r[idx["MktCarrier"]]] += 1
        mc = r[idx["MktCoupons"]]
        if mc in ("1", "2") and len(codes) == int(mc)+1 \
                and all(c in major_set for c in codes) \
                and len(set(codes)) == len(codes) \
                and r[idx["MktCarrier"]] not in ("", "99") \
                and r[idx["MktCarrierChange"]] in ("0", "0.00", "") \
                and r[idx["SegmentViaGroup"]] in ("", "Null", "null"):
            fare, bad = valid_fare(r[idx["MktAmount"]])
            if fare is not None:
                key = (codes[0], codes[1], r[idx["MktCarrier"]]) if mc == "1" \
                    else (codes[0], codes[1], codes[2], r[idx["MktCarrier"]])
                (m_nonstop if mc == "1" else m_conn).add(
                    key, fare, r[idx["PurchaseWindowGroup"]])
    st["country_pair"] = dict(st["country_pair"].most_common(20))
    st["canada_carrier"] = dict(st["canada_carrier"].most_common(20))
    out["market"] = st
    rep, _ = support_report(cands, m_nonstop, m_conn,
                            "directional market incl Canada MAJOR")
    out["market_support_incl_canada"] = {
        k: rep[k] for k in ("support_min_all", "support_min_us", "by_carrier_us")}
    ca_cands = [c for c in cands
                if {c["origin"], c["hidden_city"], c["beyond"]} & CANADA]
    out["market_support_canada_candidates_only"] = buckets(
        [min(len(m_nonstop.get((c["origin"], c["hidden_city"], c["carrier"]))),
             len(m_conn.get((c["origin"], c["hidden_city"], c["beyond"],
                             c["carrier"])))) for c in ca_cands])
    out["canada_candidates"] = len(ca_cands)
    # Ticket: one-way paths touching Canada MAJOR
    meta, rows = open_csv(paths["TICKET"]); header = next(rows)
    idx = {c: i for i, c in enumerate(header)}
    st = {"rows": 0, "origin_country": collections.Counter(),
          "canada_major_rows": 0, "canada_oneway_1or2coupon": 0,
          "canada_carrier": collections.Counter()}
    for r in rows:
        if len(r) != len(header): continue
        st["rows"] += 1
        st["origin_country"][r[idx["OriginCountry"]]] += 1
        codes = r[idx["AirportGroupString"]].split(":")
        if set(codes) & CANADA:
            st["canada_major_rows"] += 1
            st["canada_carrier"][r[idx["MktCarrierGroupString"]]] += 1
            if r[idx["RoundTrip"]] in ("0", "0.00") and r[idx["Coupons"]] in ("1", "2"):
                st["canada_oneway_1or2coupon"] += 1
    st["origin_country"] = dict(st["origin_country"].most_common(20))
    st["canada_carrier"] = dict(st["canada_carrier"].most_common(20))
    out["ticket"] = st
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--month", default="202609")
    ap.add_argument("--release", default="15DEC2026")
    ap.add_argument("--candidates-dir", default=os.path.join(REPO, "data"))
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--skip-download", action="store_true")
    ap.add_argument("--skip-market", action="store_true")
    ap.add_argument("--out", default=os.path.join(BASE, "db1c_pilot_results.json"))
    ap.add_argument("--canada-only", action="store_true",
                    help="only run Canada-gap check on already-downloaded raw")
    args = ap.parse_args()
    if args.canada_only:
        major, _ = major_us()
        cands, _ = load_candidates(args.candidates_dir)
        paths = {t: os.path.join(
            RAW, f"DB1C.{t}.{args.month}.{args.release}.csv.zip")
            for t in ("TICKET", "MARKET")}
        res = canada_check(paths, major, cands)
        outp = os.path.join(BASE, "db1c_canada_check.json")
        with open(outp, "w") as f: json.dump(res, f, indent=1, default=str)
        log("wrote", outp); print(json.dumps(res, indent=1, default=str)[:4000])
        return
    os.makedirs(RAW, exist_ok=True)
    major, us_major = major_us()
    cands, cand_hashes = load_candidates(args.candidates_dir)
    log(f"MAJOR {len(major)} airports, US subset {len(us_major)}; "
        f"candidates {len(cands)} from {args.candidates_dir}")
    results = {"month": args.month, "release": args.release,
               "major_airports": len(major), "us_major_airports": len(us_major),
               "canada_airports": sorted(CANADA),
               "candidate_files_sha256": cand_hashes,
               "candidates": len(cands), "downloads": {}, "tables": {}}
    paths = {}
    for table in TABLES:
        if args.skip_market and table == "MARKET":
            continue
        if args.skip_download:
            p = os.path.join(RAW, f"DB1C.{table}.{args.month}.{args.release}.csv.zip")
            assert os.path.exists(p), p
            paths[table] = p
        else:
            paths[table], info = download_csv_entry(
                table, args.month, args.release, args.workers)
            results["downloads"][table] = info
    # Segment (small) + Coupon via-flag pass needs eligible itins first.
    log("ticket pass 1 (collect eligible itins)")
    t_st, _, _, itins = ticket_pass(paths["TICKET"], us_major, collect_itins=True)
    log(f"  rows={t_st['rows']} eligible={t_st['eligible']} {t_st['seconds']}s")
    log("coupon pass (via flags + field stats)")
    c_st, via_itins = coupon_pass(paths["COUPON"], itins)
    log(f"  rows={c_st['rows']} via_coupons={c_st['via_nonempty']} "
        f"eligible_via_itins={len(via_itins)} {c_st['seconds']}s")
    del itins
    log("ticket pass 2 (exclude via itineraries)")
    t2_st, nonstop, conn, _ = ticket_pass(paths["TICKET"], us_major,
                                          exclude_itins=via_itins)
    log(f"  eligible={t2_st['eligible']} excluded_via={t2_st['excluded_via']} "
        f"{t2_st['seconds']}s")
    results["tables"]["TICKET"] = t2_st
    results["tables"]["TICKET_pass1_eligible_before_via_exclusion"] = t_st["eligible"]
    results["tables"]["COUPON"] = c_st
    rep, recs = support_report(cands, nonstop, conn, "one-way ticket (primary)")
    results["primary_one_way"] = rep
    log("primary support (US):", rep["support_min_us"])
    # candidate-level support file (small, committable)
    sup_path = os.path.join(BASE, f"db1c_candidate_support_{args.month}.csv.gz")
    with gzip.open(sup_path, "wt", newline="") as f:
        w = csv.writer(f)
        w.writerow(["origin","hidden_city","beyond","carrier","score",
                    "n_nonstop_oneway","median_nonstop_oneway",
                    "n_conn_oneway","median_conn_oneway","gap_pct_oneway"])
        for r in recs:
            w.writerow([r["origin"], r["hidden_city"], r["beyond"], r["carrier"],
                        r["score"], r["n_nonstop"],
                        round(r["median_nonstop"], 2) if r["median_nonstop"] else "",
                        r["n_conn"],
                        round(r["median_conn"], 2) if r["median_conn"] else "",
                        round(r["gap_pct"], 2) if "gap_pct" in r else ""])
    results["candidate_support_file"] = sup_path
    del nonstop, conn, recs
    if not args.skip_market:
        log("market pass (directional sensitivity)")
        m_st, m_nonstop, m_conn = market_pass(paths["MARKET"], us_major)
        log(f"  rows={m_st['rows']} eligible={m_st['eligible']} {m_st['seconds']}s")
        results["tables"]["MARKET"] = m_st
        m_rep, _ = support_report(cands, m_nonstop, m_conn,
                                  "directional market incl round-trip halves")
        results["sensitivity_directional_market"] = m_rep
        log("market support (US):", m_rep["support_min_us"])
        del m_nonstop, m_conn
    log("segment pass")
    s_st = segment_pass(paths["SEGMENT"])
    log(f"  rows={s_st['rows']} distinct_coupons={s_st['distinct_coupons']} "
        f"{s_st['seconds']}s")
    results["tables"]["SEGMENT"] = s_st
    if not args.skip_market:
        log("canada check")
        results["canada_check"] = canada_check(paths, major, cands)
        log("canada market rows touching CA MAJOR:",
            results["canada_check"]["market"]["canada_major_rows"])
    results["peak_rss_mb"] = round(
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    with open(args.out, "w") as f:
        json.dump(results, f, indent=1, default=str)
    log("wrote", args.out, "peak RSS MB", results["peak_rss_mb"])

if __name__ == "__main__":
    main()
