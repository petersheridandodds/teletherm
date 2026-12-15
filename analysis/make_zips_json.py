#!/usr/bin/env python3
"""
Build site/data/zips.json: {"05401": [lat, lon], ...} from the US Census
ZCTA Gazetteer file (public domain).  ZCTAs are the Census approximation of
ZIP codes; PO-box-only ZIPs are absent, which is fine for finding the nearest
weather station.

Download once (from analysis/); a newer year's file works the same way:
    curl -fsSL -o ../data/raw/zcta_gazetteer.zip \\
      https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_zcta_national.zip
    python3 make_zips_json.py

The gazetteer is a text file (tab- or pipe-delimited, depending on the year)
with columns GEOID, ALAND, AWATER, ALAND_SQMI, AWATER_SQMI, INTPTLAT, INTPTLONG.
Coordinates are rounded to 3 decimals (about 350 feet).
"""

import io
import json
import os
import zipfile

RAW_ZIP = os.path.join("..", "data", "raw", "zcta_gazetteer.zip")
OUT_PATH = os.path.join("..", "site", "data", "zips.json")


def main():
    zips = {}
    with zipfile.ZipFile(RAW_ZIP) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith(".txt")]
        if not names:
            raise SystemExit("no .txt file inside " + RAW_ZIP)
        with archive.open(names[0]) as handle:
            text = io.TextIOWrapper(handle, encoding="utf-8", errors="replace")
            header_line = text.readline()
            delimiter = "|" if "|" in header_line else "\t"
            header = [h.strip() for h in header_line.split(delimiter)]
            geoid_col = header.index("GEOID")
            lat_col = header.index("INTPTLAT")
            lon_col = header.index("INTPTLONG")
            for line in text:
                parts = line.rstrip("\r\n").split(delimiter)
                if len(parts) <= lon_col:
                    continue
                zcta = parts[geoid_col].strip()
                lat = round(float(parts[lat_col]), 3)
                lon = round(float(parts[lon_col]), 3)
                zips[zcta] = [lat, lon]
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", newline="\n") as out:
        json.dump(out_sorted(zips), out, separators=(",", ":"))
        out.write("\n")
    print(f"wrote {len(zips)} zip codes to {OUT_PATH} ({os.path.getsize(OUT_PATH)} bytes)")


def out_sorted(zips):
    return {k: zips[k] for k in sorted(zips)}


if __name__ == "__main__":
    main()
