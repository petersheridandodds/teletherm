#!/usr/bin/env python3
"""
Build the compact per-window files the maps page animates from.

Reads:  ../site/data/stations/<id>.json  (written by teletherm.py)
Writes: ../site/data/maps/maps_<W>.json   for each window length W

Structure of maps_025.json:
    {
      "window": 25,
      "year0": 1893,            first end-year with any station
      "year1": 2025,            last end-year
      "stations": [
        {"id": "USW00014742", "name": "Burlington International Airport",
         "state": "VT", "lat": 44.47, "lon": -73.15,
         "sd": "...", "se": "...", "wd": "...", "we": "..."},
        ...
      ]
    }
Each of sd/se/wd/we is a string with one 3-character base-36 token per
end-year from year0 to year1: the Summer Teletherm day (sd), its extent
(se), the Winter Teletherm day (wd), its extent (we).  "000" means no
Teletherm for that window.  3 base-36 digits cover 0..46655, so days
(1..365) and extents (1..365) fit with room.

Usage (from analysis/):
    python3 make_maps_json.py
"""

import glob
import json
import os

STATIONS_DIR = os.path.join("..", "site", "data", "stations")
OUT_DIR = os.path.join("..", "site", "data", "maps")
WINDOWS = (10, 25, 33, 50)
DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def base36(n):
    if n <= 0:
        return "000"
    out = ""
    while n > 0:
        out = DIGITS[n % 36] + out
        n //= 36
    return out.rjust(3, "0")


def main():
    paths = sorted(glob.glob(os.path.join(STATIONS_DIR, "*.json")))
    stations = []
    for path in paths:
        with open(path) as handle:
            stations.append(json.load(handle))
    print(f"read {len(stations)} station files")
    os.makedirs(OUT_DIR, exist_ok=True)

    for W in WINDOWS:
        key = str(W)
        years_seen = set()
        for st in stations:
            for rec in st["windows"].get(key, []):
                years_seen.add(rec["y"])
        if not years_seen:
            continue
        year0 = min(years_seen)
        year1 = max(years_seen)
        nyears = year1 - year0 + 1
        out_stations = []
        for st in stations:
            sd = ["000"] * nyears
            se = ["000"] * nyears
            wd = ["000"] * nyears
            we = ["000"] * nyears
            for rec in st["windows"].get(key, []):
                i = rec["y"] - year0
                if rec["s"] is not None:
                    sd[i] = base36(rec["s"]["d"])
                    se[i] = base36(rec["s"]["e"])
                if rec["w"] is not None:
                    wd[i] = base36(rec["w"]["d"])
                    we[i] = base36(rec["w"]["e"])
            out_stations.append(
                {
                    "id": st["id"],
                    "name": st["name"],
                    "state": st["state"],
                    "lat": round(st["lat"], 3),
                    "lon": round(st["lon"], 3),
                    "sd": "".join(sd),
                    "se": "".join(se),
                    "wd": "".join(wd),
                    "we": "".join(we),
                }
            )
        payload = {"window": W, "year0": year0, "year1": year1, "stations": out_stations}
        out_path = os.path.join(OUT_DIR, f"maps_{W:03d}.json")
        with open(out_path, "w", newline="\n") as handle:
            json.dump(payload, handle, separators=(",", ":"))
            handle.write("\n")
        print(f"wrote {out_path}: {len(out_stations)} stations, {year0}-{year1}, {os.path.getsize(out_path)} bytes")


if __name__ == "__main__":
    main()
