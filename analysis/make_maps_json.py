#!/usr/bin/env python3
"""
Build the compact per-region, per-window files the maps page animates from.

Reads:  ../site/data/stations/<id>.json  (written by teletherm.py)
Writes: ../site/data/maps/regions.json
        ../site/data/maps/maps_<region>_<W>.json   for each region and window W

A region is a bounding box (lon0, lat0, lon1, lat1) or, for the US, a
country code (so Alaska and Hawaii come along for the Albers USA insets).
The world file samples end-years every WORLD_STEP years to keep it small;
the others carry every year.

Structure of maps_<region>_<W>.json:
    {
      "region": "europe", "window": 25,
      "years": [1919, 1920, ...],            end-years present, in order
      "stations": [
        {"id": "...", "name": "...", "state": "VT", "country": "US", "h": "N",
         "lat": 44.47, "lon": -73.15,
         "sd": "...", "se": "...", "wd": "...", "we": "..."},
        ...
      ]
    }
Each of sd/se/wd/we is one 3-character base-36 token per entry of "years":
Summer Teletherm day, its extent, Winter Teletherm day, its extent, with
"000" meaning no Teletherm for that window.  Days are calendar day-of-year
whichever hemisphere the station is in.

Usage (from analysis/):
    python3 make_maps_json.py
"""

import glob
import json
import os
import sys

STATIONS_DIR = os.path.join("..", "site", "data", "stations")
OUT_DIR = os.path.join("..", "site", "data", "maps")
WINDOWS = (10, 25, 33, 50)
WORLD_STEP = 5
DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"

## Regions: label, then either {"country": code} or {"bbox": [lon0, lat0, lon1, lat1]}.
## Order here is the order in the page's picker.
REGIONS = [
    ("world", "World", {"bbox": [-180, -60, 180, 85]}),
    ("us", "United States", {"country": "US", "bbox": [-125, 24, -66, 50]}),
    ("canada", "Canada", {"country": "CA", "bbox": [-141, 41, -52, 84]}),
    ("mexico", "Mexico and Central America", {"bbox": [-118, 7, -77, 33]}),
    ("europe", "Europe", {"bbox": [-25, 34, 45, 72]}),
    ("russia", "Russia and Central Asia", {"bbox": [27, 35, 180, 78]}),
    ("east-asia", "East Asia", {"bbox": [73, 18, 146, 54]}),
    ("south-asia", "South Asia", {"bbox": [60, 5, 98, 38]}),
    ("southeast-asia", "Southeast Asia, north of the equator", {"bbox": [92, 0, 142, 24]}),
    ("indonesia", "Indonesia and Papua, south of the equator", {"bbox": [95, -11, 155, 0]}),
    ("middle-east", "Middle East and North Africa", {"bbox": [-18, 12, 63, 42]}),
    ("africa-north", "Africa, north of the equator", {"bbox": [-20, 0, 52, 20]}),
    ("africa-south", "Africa, south of the equator", {"bbox": [-20, -36, 52, 0]}),
    ("south-america-north", "South America, north of the equator", {"bbox": [-82, 0, -34, 13]}),
    ("south-america-south", "South America, south of the equator", {"bbox": [-82, -56, -34, 0]}),
    ("australia", "Australia and New Zealand", {"bbox": [112, -48, 180, -10]}),
]
## Every region but the world lies in one hemisphere, so each map's colour
## key has one solstice. Boxes that touch the equator use lat 0 as the edge;
## a station exactly on the equator goes to the northern box.


def base36(n):
    if n <= 0:
        return "000"
    out = ""
    while n > 0:
        out = DIGITS[n % 36] + out
        n //= 36
    return out.rjust(3, "0")


def in_region(station, spec):
    if "country" in spec:
        return station["country"] == spec["country"]
    lon0, lat0, lon1, lat1 = spec["bbox"]
    lat = station["lat"]
    ## a box with its southern edge at the equator takes lat 0; one with its
    ## northern edge there does not, so no station lands in both
    if lat1 == 0 and lat >= 0:
        return False
    return lon0 <= station["lon"] <= lon1 and lat0 <= lat <= lat1


def slim(st):
    """Keep only what the maps need: identity, position, and per-window day/extent."""
    windows = {}
    for key, recs in st["windows"].items():
        windows[key] = [
            (
                rec["y"],
                rec["s"]["d"] if rec["s"] else 0,
                rec["s"]["e"] if rec["s"] else 0,
                rec["w"]["d"] if rec["w"] else 0,
                rec["w"]["e"] if rec["w"] else 0,
            )
            for rec in recs
        ]
    return {
        "id": st["id"],
        "name": st["name"],
        "state": st.get("state", ""),
        "country": st.get("country", st["id"][0:2]),
        "hemisphere": st.get("hemisphere", "S" if st["lat"] < 0 else "N"),
        "lat": st["lat"],
        "lon": st["lon"],
        "windows": windows,
    }


def main():
    paths = sorted(glob.glob(os.path.join(STATIONS_DIR, "*.json")))
    stations = []
    for k, path in enumerate(paths):
        with open(path) as handle:
            stations.append(slim(json.load(handle)))
        if (k + 1) % 2000 == 0:
            print(f"  read {k + 1} station files", file=sys.stderr)
    print(f"read {len(stations)} station files")
    os.makedirs(OUT_DIR, exist_ok=True)

    region_index = []
    for slug, label, spec in REGIONS:
        members = [st for st in stations if in_region(st, spec)]
        if not members:
            continue
        entry = {"slug": slug, "label": label, "stations": len(members)}
        entry.update(spec)
        hemis = sorted(set(st["hemisphere"] for st in members))
        entry["hemispheres"] = "".join(hemis)   # "N", "S", or "NS"
        region_index.append(entry)
        for W in WINDOWS:
            key = str(W)
            years_seen = set()
            for st in members:
                for rec in st["windows"].get(key, []):
                    years_seen.add(rec[0])
            if not years_seen:
                continue
            year0 = min(years_seen)
            year1 = max(years_seen)
            if slug == "world":
                years = list(range(year1, year0 - 1, -WORLD_STEP))[::-1]
            else:
                years = list(range(year0, year1 + 1))
            index = {y: i for i, y in enumerate(years)}
            out_stations = []
            for st in members:
                n = len(years)
                sd = ["000"] * n
                se = ["000"] * n
                wd = ["000"] * n
                we = ["000"] * n
                for rec in st["windows"].get(key, []):
                    i = index.get(rec[0])
                    if i is None:
                        continue
                    if rec[1] > 0:
                        sd[i] = base36(rec[1])
                        se[i] = base36(rec[2])
                    if rec[3] > 0:
                        wd[i] = base36(rec[3])
                        we[i] = base36(rec[4])
                out_stations.append(
                    {
                        "id": st["id"],
                        "name": st["name"],
                        "state": st.get("state", ""),
                        "country": st["country"],
                        "h": st["hemisphere"],
                        "lat": round(st["lat"], 3),
                        "lon": round(st["lon"], 3),
                        "sd": "".join(sd),
                        "se": "".join(se),
                        "wd": "".join(wd),
                        "we": "".join(we),
                    }
                )
            payload = {"region": slug, "window": W, "years": years, "stations": out_stations}
            out_path = os.path.join(OUT_DIR, f"maps_{slug}_{W:03d}.json")
            with open(out_path, "w", newline="\n") as handle:
                json.dump(payload, handle, separators=(",", ":"))
                handle.write("\n")
        print(f"{label}: {len(members)} stations")

    with open(os.path.join(OUT_DIR, "regions.json"), "w", newline="\n") as handle:
        json.dump({"windows": list(WINDOWS), "regions": region_index}, handle, separators=(",", ":"))
        handle.write("\n")
    print(f"wrote regions.json with {len(region_index)} regions")


if __name__ == "__main__":
    main()
