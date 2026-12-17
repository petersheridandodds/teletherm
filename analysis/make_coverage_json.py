#!/usr/bin/env python3
"""
Build the compact station-coverage JSON used by the website.

Reads (from ../data/parsed/):
    stations.csv    id, network, coopid, lat, lon, elev_m, state, name
    coverage.csv    id, year, element, ndays, nvalid, fraction

Writes:
    ../site/data/coverage.json

Structure:
    {
      "version":   "<GHCN version string, if raw/ghcnd-version.txt exists>",
      "built":     "YYYY-MM-DD",
      "year0":     1853,
      "year1":     <last complete year>,
      "stations": [
        {
          "id":    "USW00014742",
          "coop":  "431081",
          "name":  "Burlington International Airport",
          "state": "VT",
          "lat":   44.4683,
          "lon":   -73.15,
          "tmax":  "000...f",      one hex digit per year, year0..year1
          "tmin":  "000...f"
        },
        ...
      ]
    }

Each hex digit is the fraction of error-free days in that year, quantised to
sixteen levels: 0 = no data (or none usable), f = complete.  The 80% rule
corresponds to level >= 12 (0.8 * 15).  Years are only counted as complete
if the station-year has the full count of days (ndays >= 365), which drops
the current partial year.

Usage (from analysis/):
    python3 make_coverage_json.py
"""

import csv
import datetime
import json
import os
import re
from collections import defaultdict

PARSED_DIR = os.path.join("..", "data", "parsed")
RAW_DIR = os.path.join("..", "data", "raw")
OUT_PATH = os.path.join("..", "site", "data", "coverage.json")

LEVELS = 15
HEX = "0123456789abcdef"

## Expansions for the Weather Bureau shorthand in GHCN station names.
## Applied token by token after title-casing.
NAME_TOKENS = {
    "AP": "Airport",
    "ARPT": "Airport",
    "INTL": "International",
    "MUNI": "Municipal",
    "RGNL": "Regional",
    "WSO": "",
    "WSFO": "",
    "WB": "",
    "FAA": "",
    "AWS": "",
    "EXP": "Experiment",
    "STN": "Station",
    "STA": "Station",
    "EXPT": "Experiment",
    "AGR": "Agricultural",
    "AGRI": "Agricultural",
    "RES": "Research",
    "CTR": "Center",
    "CO": "County",
    "FT": "Fort",
    "MT": "Mount",
    "MTN": "Mountain",
    "PT": "Point",
    "LK": "Lake",
    "RVR": "River",
    "VLY": "Valley",
    "SPGS": "Springs",
    "SPRGS": "Springs",
    "JCT": "Junction",
    "HTS": "Heights",
    "NTL": "National",
    "NATL": "National",
    "PK": "Park",
    "DAM": "Dam",
    "RNGR": "Ranger",
    "RS": "Ranger Station",
    "N": "North",
    "S": "South",
    "E": "East",
    "W": "West",
    "NE": "Northeast",
    "NW": "Northwest",
    "SE": "Southeast",
    "SW": "Southwest",
    "NNE": "North-Northeast",
    "NNW": "North-Northwest",
    "SSE": "South-Southeast",
    "SSW": "South-Southwest",
    "ENE": "East-Northeast",
    "ESE": "East-Southeast",
    "WNW": "West-Northwest",
    "WSW": "West-Southwest",
    "ST": "St.",
    "MC": "Mc",
}

## Tokens like "3NE", "12 SSW" are distance-direction codes: keep as "3 NE".
DISTANCE_DIRECTION = re.compile(r"^(\d+)([NSEW]{1,3})$")


def clean_station_name(raw_name):
    """Turn 'BURLINGTON INTL AP' into 'Burlington International Airport'."""
    tokens = raw_name.split()
    cleaned = []
    for token in tokens:
        match = DISTANCE_DIRECTION.match(token)
        if match:
            cleaned.append(match.group(1) + " " + match.group(2))
            continue
        if token in NAME_TOKENS:
            replacement = NAME_TOKENS[token]
            if replacement != "":
                cleaned.append(replacement)
            continue
        cleaned.append(token.capitalize())
    name = " ".join(cleaned)
    ## "Mc Donald" -> "McDonald"
    name = re.sub(r"\bMc (\w)", lambda m: "Mc" + m.group(1).upper(), name)
    return name


def quantise(fraction):
    level = int(round(fraction * LEVELS))
    if level < 0:
        level = 0
    if level > LEVELS:
        level = LEVELS
    return HEX[level]


def main():
    stations = []
    with open(os.path.join(PARSED_DIR, "stations.csv"), newline="") as handle:
        for row in csv.DictReader(handle):
            stations.append(row)

    coverage = defaultdict(dict)
    years_seen = set()
    current_year = datetime.date.today().year
    with open(os.path.join(PARSED_DIR, "coverage.csv"), newline="") as handle:
        for row in csv.DictReader(handle):
            year = int(row["year"])
            ## the calendar year in progress is not a year yet
            if year >= current_year:
                continue
            years_seen.add(year)
            coverage[row["id"]][(year, row["element"])] = float(row["fraction"])

    year0 = min(years_seen)
    year1 = max(years_seen)
    nyears = year1 - year0 + 1
    print(f"years {year0}-{year1} ({nyears})")

    records = []
    for station in sorted(stations, key=lambda s: s["id"]):
        station_id = station["id"]
        tmax_chars = []
        tmin_chars = []
        for year in range(year0, year1 + 1):
            tmax_chars.append(quantise(coverage[station_id].get((year, "TMAX"), 0.0)))
            tmin_chars.append(quantise(coverage[station_id].get((year, "TMIN"), 0.0)))
        records.append(
            {
                "id": station_id,
                "country": station.get("country", station_id[0:2]),
                "hcn": int(station.get("hcn", 1)),
                "coop": station["coopid"],
                "name": clean_station_name(station["name"]),
                "state": station["state"],
                "lat": float(station["lat"]),
                "lon": float(station["lon"]),
                "tmax": "".join(tmax_chars),
                "tmin": "".join(tmin_chars),
            }
        )

    version = ""
    version_path = os.path.join(RAW_DIR, "ghcnd-version.txt")
    if os.path.exists(version_path):
        with open(version_path) as handle:
            first_line = handle.readline()
        match = re.search(r"is (\S+)", first_line)
        if match:
            version = match.group(1)

    payload = {
        "version": version,
        "built": datetime.date.today().isoformat(),
        "year0": year0,
        "year1": year1,
        "stations": records,
    }

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", newline="\n") as handle:
        json.dump(payload, handle, separators=(",", ":"))
        handle.write("\n")
    size = os.path.getsize(OUT_PATH)
    print(f"wrote {OUT_PATH}: {len(records)} stations, {size} bytes")


if __name__ == "__main__":
    main()
