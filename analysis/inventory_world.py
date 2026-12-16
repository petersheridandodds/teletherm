#!/usr/bin/env python3
"""
How much of the world has long daily temperature records?

Reads ../data/raw/ghcnd-inventory.txt and ../data/raw/ghcnd-countries.txt
(both fetched by data/fetch_ghcnd_hcn.sh) and counts stations whose TMAX
and TMIN records both span at least N years, by country, with how many
of those were still reporting in the most recent complete year.

Usage (from analysis/):
    python3 inventory_world.py            # thresholds 30, 50, 100 years
    python3 inventory_world.py 40         # one threshold

Writes ../analysis/inventory_world.txt as well as printing.
"""

import collections
import os
import sys

RAW_DIR = os.path.join("..", "data", "raw")
OUT_PATH = "inventory_world.txt"
LAST_COMPLETE_YEAR = 2025


def main():
    thresholds = [int(a) for a in sys.argv[1:]] or [30, 50, 100]
    inventory = {}
    with open(os.path.join(RAW_DIR, "ghcnd-inventory.txt")) as handle:
        for line in handle:
            element = line[31:35]
            if element not in ("TMAX", "TMIN"):
                continue
            station_id = line[0:11]
            first_year = int(line[36:40])
            last_year = int(line[41:45])
            inventory.setdefault(station_id, {})[element] = (first_year, last_year)
    countries = {}
    with open(os.path.join(RAW_DIR, "ghcnd-countries.txt")) as handle:
        for line in handle:
            countries[line[0:2]] = line[3:].strip()

    lines = []
    for min_years in thresholds:
        by_country = collections.Counter()
        active = collections.Counter()
        for station_id, record in inventory.items():
            if "TMAX" not in record or "TMIN" not in record:
                continue
            start = max(record["TMAX"][0], record["TMIN"][0])
            end = min(record["TMAX"][1], record["TMIN"][1])
            if end - start + 1 < min_years:
                continue
            country = station_id[:2]
            by_country[country] += 1
            if end >= LAST_COMPLETE_YEAR:
                active[country] += 1
        total = sum(by_country.values())
        total_active = sum(active.values())
        lines.append("")
        lines.append(f"Stations with >= {min_years} years of both TMAX and TMIN: "
                     f"{total} worldwide, {total_active} reporting in {LAST_COMPLETE_YEAR}")
        lines.append(f"  {'country':30s} {'stations':>8s} {'active':>8s}")
        for country, n in by_country.most_common(25):
            lines.append(f"  {countries.get(country, country):30s} {n:8d} {active[country]:8d}")

    text = "\n".join(lines) + "\n"
    print(text)
    with open(OUT_PATH, "w", newline="\n") as out:
        out.write(text)


if __name__ == "__main__":
    main()
