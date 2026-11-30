#!/usr/bin/env python3
"""
Generuje data/schedule.json - rozkład przejazdów pociągów przez przejazd
kolejowy w Palędziu (linia 3, km 318,706, nr 003 318 706).

Źródło: GTFS "polish_trains" (dane PKP PLK) - https://mkuran.pl/gtfs/
Pociągi niezatrzymujące się w Palędziu nie mają tam wpisu w stop_times,
więc moment przejazdu liczony jest interpolacją po geometrii trasy (shapes)
między sąsiednimi postojami.

Użycie:
    python3 tools/build_schedule.py            # pobiera świeży GTFS
    python3 tools/build_schedule.py plik.zip   # używa lokalnego pliku
"""
import csv
import io
import json
import math
import re
import sys
import urllib.request
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

GTFS_URL = "https://mkuran.pl/gtfs/polish_trains.zip"
CROSSING = (52.3741405, 16.7397150)   # przejazd 003 318 706 (OSM)
MAX_DIST_M = 80                       # jak blisko przejazdu musi przebiegać trasa
OUT = Path(__file__).resolve().parent.parent / "data" / "schedule.json"


def haversine(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def project(lat, lon, a, b):
    """Rzut punktu na odcinek a-b (w lokalnym układzie płaskim). Zwraca (dystans_m, t)."""
    kx = 111320 * math.cos(math.radians(lat))
    ky = 110540
    ax, ay = (a[1] - lon) * kx, (a[0] - lat) * ky
    bx, by = (b[1] - lon) * kx, (b[0] - lat) * ky
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / l2))
    px, py = ax + t * dx, ay + t * dy
    return math.hypot(px, py), t


def hms(s):
    h, m, sec = s.split(":")
    return int(h) * 3600 + int(m) * 60 + int(sec)


def rows(zf, name):
    with zf.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))


def main():
    if len(sys.argv) > 1:
        zf = zipfile.ZipFile(sys.argv[1])
    else:
        print("Pobieram", GTFS_URL, file=sys.stderr)
        req = urllib.request.Request(GTFS_URL, headers={"User-Agent": "kiedyprzejazd-build"})
        zf = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(req).read()))

    lat0, lon0 = CROSSING
    box = 0.01  # ~1 km - wstępny filtr

    # 1) shapes przechodzące obok przejazdu -> dystans (km) w punkcie przejazdu
    print("Analizuję shapes...", file=sys.stderr)
    near = set()
    for r in rows(zf, "shapes.txt"):
        if abs(float(r["shape_pt_lat"]) - lat0) < box and abs(float(r["shape_pt_lon"]) - lon0) < box:
            near.add(r["shape_id"])
    pts = defaultdict(list)
    for r in rows(zf, "shapes.txt"):
        if r["shape_id"] in near:
            pts[r["shape_id"]].append((int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]),
                                       float(r["shape_pt_lon"]), float(r["shape_dist_traveled"] or 0)))
    shape_km = {}
    for sid, p in pts.items():
        p.sort()
        best = None
        for i in range(len(p) - 1):
            a, b = p[i], p[i + 1]
            d, t = project(lat0, lon0, (a[1], a[2]), (b[1], b[2]))
            if best is None or d < best[0]:
                best = (d, a[3] + t * (b[3] - a[3]))
        if best and best[0] <= MAX_DIST_M:
            shape_km[sid] = best[1]

    # 2) kursy na tych shapes
    trips = {}
    for r in rows(zf, "trips.txt"):
        if r["shape_id"] in shape_km:
            trips[r["trip_id"]] = r
    routes = {r["route_id"]: r for r in rows(zf, "routes.txt")}
    stops = {r["stop_id"]: r for r in rows(zf, "stops.txt")}

    # 3) czasy - interpolacja między postojami
    st = defaultdict(list)
    for r in rows(zf, "stop_times.txt"):
        if r["trip_id"] in trips:
            st[r["trip_id"]].append((int(r["stop_sequence"]), float(r["shape_dist_traveled"] or 0),
                                     hms(r["arrival_time"]), hms(r["departure_time"]), r["stop_id"]))

    services = defaultdict(list)
    for r in rows(zf, "calendar_dates.txt"):
        if r["exception_type"] == "1":
            services[r["service_id"]].append(r["date"])

    passes = []
    for tid, trip in trips.items():
        seq = sorted(st.get(tid, []))
        if len(seq) < 2:
            continue
        km = shape_km[trip["shape_id"]]
        t = None
        for i in range(len(seq) - 1):
            a, b = seq[i], seq[i + 1]
            if a[1] <= km <= b[1]:
                if abs(km - a[1]) < 0.05:
                    t = a[3]
                elif abs(b[1] - km) < 0.05:
                    t = b[2]
                else:
                    f = (km - a[1]) / (b[1] - a[1]) if b[1] > a[1] else 0
                    t = a[3] + f * (b[2] - a[3])
                # kierunek: na zachód (Zbąszynek) jeśli następny postój ma mniejszą długość geogr.
                nxt = stops.get(b[4], {})
                prv = stops.get(a[4], {})
                west = float(nxt.get("stop_lon", 0) or 0) < float(prv.get("stop_lon", 0) or 0)
                break
        if t is None:
            continue
        route = routes.get(trip["route_id"], {})
        name = re.sub(r"\s*\(.*?\)|\s+\d+$", "", trip.get("plk_train_name") or "").strip()
        passes.append({
            "t": int(round(t)),
            "op": route.get("agency_id", ""),
            "cat": trip.get("plk_category_code") or "",
            "no": trip.get("plk_train_number") or trip.get("trip_short_name") or "",
            "name": name.title() if name.isupper() and not re.search(r"\d", name) else name,
            "to": trip.get("trip_headsign") or "",
            "w": 1 if west else 0,
            "d": sorted(services.get(trip["service_id"], [])),
        })

    # kompresja dat: indeksy względem listy dni
    days = sorted({d for p in passes for d in p["d"]})
    idx = {d: i for i, d in enumerate(days)}
    for p in passes:
        p["d"] = [idx[d] for d in p["d"]]
    passes.sort(key=lambda p: p["t"])

    feed = next(rows(zf, "feed_info.txt"), {})
    out = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "PKP PLK via mkuran.pl/gtfs (" + feed.get("feed_version", "") + ")",
        "crossing": {"ref": "003 318 706", "line": 3, "km": "318,706",
                     "lat": lat0, "lon": lon0},
        "days": days,
        "passes": passes,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    per_day = len([p for p in passes if 0 in p["d"]]) if days else 0
    print(f"OK: {len(passes)} kursów, {len(days)} dni ({days[0]}–{days[-1]}), "
          f"{per_day} pociągów w dniu {days[0]} -> {OUT}", file=sys.stderr)


if __name__ == "__main__":
    main()
