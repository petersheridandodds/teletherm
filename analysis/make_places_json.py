#!/usr/bin/env python3
"""
Build site/data/places.json from the US Census Places Gazetteer (public
domain): every incorporated place and census-designated place, with a
representative point, so that a typed town name can be turned into nearby
weather stations.

Download once (from analysis/); a newer year's file works the same way:
    curl -fsSL -o ../data/raw/places_gazetteer.zip \\
      https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_place_national.zip
    python3 make_places_json.py

Output: a list of [name, state, lat, lon], sorted by name, e.g.
    ["Santa Fe", "NM", 35.687, -105.938]
Legal-type suffixes ("city", "town", "CDP", "village", ...) are stripped from
the names.  Coordinates are rounded to 3 decimals.
"""

import io
import json
import os
import re
import zipfile

RAW_ZIP = os.path.join("..", "data", "raw", "places_gazetteer.zip")
OUT_PATH = os.path.join("..", "site", "data", "places.json")

SUFFIX = re.compile(
    r"\s+(city|town|village|borough|CDP|municipality|comunidad|zona urbana|"
    r"city and borough|consolidated government|metropolitan government|"
    r"metro government|unified government|urban county|corporation|"
    r"plantation|gore|grant|location|purchase|township|reservation)"
    r"(\s*\(balance\))?$",
    re.IGNORECASE,
)


def clean_name(name):
    name = SUFFIX.sub("", name.strip())
    name = re.sub(r"\s*\(balance\)$", "", name)
    return name


def main():
    places = []
    with zipfile.ZipFile(RAW_ZIP) as archive:
        names = [n for n in archive.namelist() if n.lower().endswith(".txt")]
        if not names:
            raise SystemExit("no .txt file inside " + RAW_ZIP)
        with archive.open(names[0]) as handle:
            text = io.TextIOWrapper(handle, encoding="utf-8", errors="replace")
            header_line = text.readline()
            delimiter = "|" if "|" in header_line else "\t"
            header = [h.strip() for h in header_line.split(delimiter)]
            state_col = header.index("USPS")
            name_col = header.index("NAME")
            lat_col = header.index("INTPTLAT")
            lon_col = header.index("INTPTLONG")
            for line in text:
                parts = line.rstrip("\r\n").split(delimiter)
                if len(parts) <= lon_col:
                    continue
                places.append(
                    [
                        clean_name(parts[name_col]),
                        parts[state_col].strip(),
                        round(float(parts[lat_col]), 3),
                        round(float(parts[lon_col]), 3),
                    ]
                )
    places.sort(key=lambda p: (p[0].lower(), p[1]))
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", newline="\n") as out:
        json.dump(places, out, separators=(",", ":"), ensure_ascii=False)
        out.write("\n")
    print(f"wrote {len(places)} places to {OUT_PATH} ({os.path.getsize(OUT_PATH)} bytes)")


if __name__ == "__main__":
    main()
