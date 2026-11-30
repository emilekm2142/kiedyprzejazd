#!/usr/bin/env python3
"""
Generuje data/schedule.json - rozkład przejazdów pociągów przez przejazdy
kolejowe w okolicy Dopiewa (linia 3 Poznań - Zbąszynek, linia 357 w Szreniawie).

Źródło: GTFS "polish_trains" (dane PKP PLK) - https://mkuran.pl/gtfs/
Pociągi niezatrzymujące się przy przejeździe nie mają tam wpisu w stop_times,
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
from pathlib import Path

GTFS_URL = "https://mkuran.pl/gtfs/polish_trains.zip"
MAX_DIST_M = 80   # jak blisko przejazdu musi przebiegać trasa
OUT = Path(__file__).resolve().parent.parent / "data" / "schedule.json"

# Przejazdy z rogatkami (lokalizacje i numery z OpenStreetMap / tabliczek PLK).
# Kolejność = kolejność w selektorze. Pierwszy jest domyślny.
CROSSINGS = [
    {"id": "paledzie", "place": "Palędzie", "street": "ul. Pocztowa", "ref": "003 318 706",
     "line": 3, "km": "318,706", "lat": 52.374119, "lon": 16.739695},
    {"id": "paledzie-lesna", "place": "Palędzie", "street": "ul. Leśna", "ref": "003 319 486",
     "line": 3, "km": "319,486", "lat": 52.371810, "lon": 16.729164},
    {"id": "dopiewiec", "place": "Dopiewiec", "street": "ul. Kolejowa", "ref": "003 321 420",
     "line": 3, "km": "321,420", "lat": 52.363106, "lon": 16.704508},
    {"id": "dopiewo-szkolna", "place": "Dopiewo", "street": "ul. Szkolna", "ref": "003 322 183",
     "line": 3, "km": "322,183", "lat": 52.359696, "lon": 16.694842},
    {"id": "dopiewo", "place": "Dopiewo", "street": "ul. Wyzwolenia", "ref": "003 323 388",
     "line": 3, "km": "323,388", "lat": 52.354262, "lon": 16.679488},
    {"id": "podloziny", "place": "Podłoziny", "street": "ul. Bukowska", "ref": "003 326 144",
     "line": 3, "km": "326,144", "lat": 52.346381, "lon": 16.642076},
    {"id": "skrzynki", "place": "Skrzynki", "street": "ul. Otuska", "ref": "003 329 186",
     "line": 3, "km": "329,186", "lat": 52.346677, "lon": 16.597468},
    {"id": "poznan-kopanina", "place": "Poznań", "street": "ul. Kopanina", "ref": "003 310 393",
     "line": 3, "km": "310,393", "lat": 52.379610, "lon": 16.861482},
    {"id": "szreniawa", "place": "Szreniawa", "street": "ul. Dworcowa", "ref": "357 103 193",
     "line": 357, "km": "103,193", "lat": 52.316917, "lon": 16.797137},
]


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

    box = 0.01  # ~1 km - wstępny filtr
    nc = len(CROSSINGS)

    # 1) shapes przechodzące obok przejazdów -> dystans (km) w punkcie każdego przejazdu
    print("Analizuję shapes...", file=sys.stderr)
    near = set()
    for r in rows(zf, "shapes.txt"):
        la, lo = float(r["shape_pt_lat"]), float(r["shape_pt_lon"])
        if any(abs(la - c["lat"]) < box and abs(lo - c["lon"]) < box for c in CROSSINGS):
            near.add(r["shape_id"])
    pts = defaultdict(list)
    for r in rows(zf, "shapes.txt"):
        if r["shape_id"] in near:
            pts[r["shape_id"]].append((int(r["shape_pt_sequence"]), float(r["shape_pt_lat"]),
                                       float(r["shape_pt_lon"]), float(r["shape_dist_traveled"] or 0)))
    shape_km = {}  # shape_id -> [km albo None dla każdego przejazdu]
    for sid, p in pts.items():
        p.sort()
        kms = []
        for c in CROSSINGS:
            best = None
            for i in range(len(p) - 1):
                a, b = p[i], p[i + 1]
                if abs(a[1] - c["lat"]) > box and abs(b[1] - c["lat"]) > box:
                    continue
                d, t = project(c["lat"], c["lon"], (a[1], a[2]), (b[1], b[2]))
                if best is None or d < best[0]:
                    best = (d, a[3] + t * (b[3] - a[3]))
            kms.append(best[1] if best and best[0] <= MAX_DIST_M else None)
        if any(k is not None for k in kms):
            shape_km[sid] = kms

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

    def pass_time(seq, km):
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
                # kierunek: "na zachód", jeśli następny postój ma mniejszą długość geogr.
                west = float(stops.get(b[4], {}).get("stop_lon", 0) or 0) < \
                    float(stops.get(a[4], {}).get("stop_lon", 0) or 0)
                return int(round(t)), west
        return None, None

    passes = []
    for tid, trip in trips.items():
        seq = sorted(st.get(tid, []))
        if len(seq) < 2:
            continue
        times, west = [], None
        for km in shape_km[trip["shape_id"]]:
            t, w = pass_time(seq, km) if km is not None else (None, None)
            times.append(t)
            if w is not None and west is None:
                west = w
        if all(t is None for t in times):
            continue
        route = routes.get(trip["route_id"], {})
        name = re.sub(r"\s*\(.*?\)|\s+\d+$", "", trip.get("plk_train_name") or "").strip()
        passes.append({
            "t": times,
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
    passes.sort(key=lambda p: (min(t for t in p["t"] if t is not None), p["no"]))

    feed = next(rows(zf, "feed_info.txt"), {})
    out = {
        "source": "PKP PLK via mkuran.pl/gtfs (" + feed.get("feed_version", "") + ")",
        "crossings": CROSSINGS,
        "days": days,
        "passes": passes,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"OK: {len(passes)} kursów, {len(days)} dni ({days[0]}–{days[-1]}) -> {OUT}", file=sys.stderr)
    for i, c in enumerate(CROSSINGS):
        n = sum(1 for p in passes if p["t"][i] is not None and 1 in p["d"])
        print(f"  {c['place']}, {c['street']}: {n} pociągów w dniu {days[1]}", file=sys.stderr)


if __name__ == "__main__":
    main()
