#!/usr/bin/env python3
"""
Parse the GHCN-Daily HCN tarball into per-station daily TMAX/TMIN files,
a station roster, and a coverage table.

Input (in raw/):
    ghcnd_hcn.tar.gz     one .dly file per HCN station, full period of record
    ghcnd-stations.txt   station metadata; HCN flag in columns 77-79
    mingle-list.txt      source identifiers merged into each station (gives COOP IDs
                         for the ~78 HCN stations carried under WBAN "USW" IDs)

Output (in parsed/):
    stations.csv              id, network, coopid, lat, lon, elev_m, state, name
                              network is COOP or WBAN; coopid blank if unresolved
    daily/<id>.csv            year, month, day, tmax_f, tmin_f  (blank = missing or flagged)
    coverage.csv              id, year, element, ndays, nvalid, fraction

Temperatures are converted from tenths of degrees C to degrees F.
Any value with a non-blank QFLAG (failed a QA check) is treated as missing.

.dly fixed-width layout (one line = one station-month-element):
    ID        cols   1-11
    YEAR      cols  12-15
    MONTH     cols  16-17
    ELEMENT   cols  18-21
    then 31 x (VALUE 5 chars, MFLAG 1, QFLAG 1, SFLAG 1), starting at col 22
"""

import calendar
import csv
import io
import os
import sys
import tarfile
from collections import defaultdict

RAW_DIR = "raw"
OUT_DIR = "parsed"
ELEMENTS = ("TMAX", "TMIN")
MISSING = -9999


def tenths_c_to_f(value_tenths_c):
    return value_tenths_c / 10.0 * 9.0 / 5.0 + 32.0


## Source codes in mingle-list.txt whose identifier carries a six-digit COOP ID.
COOP_SOURCE_CODES = ("0", "6", "7", "K")


def parse_mingle_list(path):
    """
    Return dict GHCN id -> COOP id from mingle-list.txt.

    Layout: ID cols 1-11, N cols 13-14, then repeated pairs of a one-char
    source code and an 11-char identifier, 14 chars per pair from col 16.
    Burlington, for example, lists source 0 as 00000431081.
    """
    coop_by_id = {}
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            station_id = line[0:11]
            try:
                nsources = int(line[12:14])
            except ValueError:
                continue
            for source_index in range(nsources):
                offset = 15 + 14 * source_index
                code = line[offset:offset + 1]
                identifier = line[offset + 2:offset + 13].strip()
                if code in COOP_SOURCE_CODES:
                    digits = "".join(ch for ch in identifier if ch.isdigit())
                    if len(digits) >= 6:
                        coop_by_id[station_id] = digits[-6:]
    return coop_by_id


def parse_station_roster(path, coop_by_id):
    """Return a list of HCN station dicts from ghcnd-stations.txt."""
    stations = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            hcn_flag = line[76:79].strip()
            if hcn_flag != "HCN":
                continue
            station_id = line[0:11]
            network_code = station_id[2]
            if network_code == "C":
                network = "COOP"
                coopid = station_id[5:11]
            elif network_code == "W":
                network = "WBAN"
                coopid = coop_by_id.get(station_id, "")
            else:
                network = network_code
                coopid = coop_by_id.get(station_id, "")
            record = {
                "id": station_id,
                "network": network,
                "coopid": coopid,
                "lat": float(line[12:20]),
                "lon": float(line[21:30]),
                "elev_m": float(line[31:37]),
                "state": line[38:40].strip(),
                "name": line[41:71].strip(),
            }
            stations.append(record)
    return stations


def parse_dly_text(text):
    """
    Parse one station's .dly contents.

    Returns:
        daily    dict keyed (year, month, day) -> {"TMAX": f or None, "TMIN": f or None}
        counts   dict keyed (year, element) -> [ndays, nvalid]
    """
    daily = defaultdict(dict)
    counts = defaultdict(lambda: [0, 0])
    for line in text.splitlines():
        element = line[17:21]
        if element not in ELEMENTS:
            continue
        year = int(line[11:15])
        month = int(line[15:17])
        days_in_month = calendar.monthrange(year, month)[1]
        for day_index in range(days_in_month):
            offset = 21 + 8 * day_index
            raw_value = line[offset:offset + 5]
            qflag = line[offset + 6:offset + 7]
            value = int(raw_value)
            key = (year, month, day_index + 1)
            counts[(year, element)][0] += 1
            if value == MISSING or qflag.strip() != "":
                daily[key][element] = None
            else:
                daily[key][element] = tenths_c_to_f(value)
                counts[(year, element)][1] += 1
    return daily, counts


def write_station_daily(path, daily):
    with open(path, "w", newline="\n") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["year", "month", "day", "tmax_f", "tmin_f"])
        for key in sorted(daily.keys()):
            row = daily[key]
            tmax = row.get("TMAX")
            tmin = row.get("TMIN")
            tmax_text = "" if tmax is None else f"{tmax:.1f}"
            tmin_text = "" if tmin is None else f"{tmin:.1f}"
            writer.writerow([key[0], key[1], key[2], tmax_text, tmin_text])


def main():
    tarball_path = os.path.join(RAW_DIR, "ghcnd_hcn.tar.gz")
    roster_path = os.path.join(RAW_DIR, "ghcnd-stations.txt")
    daily_dir = os.path.join(OUT_DIR, "daily")
    os.makedirs(daily_dir, exist_ok=True)

    mingle_path = os.path.join(RAW_DIR, "mingle-list.txt")
    coop_by_id = parse_mingle_list(mingle_path) if os.path.exists(mingle_path) else {}
    stations = parse_station_roster(roster_path, coop_by_id)
    unresolved = [s["id"] for s in stations if s["coopid"] == ""]
    if unresolved:
        print(f"stations with no COOP id resolved: {len(unresolved)} {unresolved[:10]}")
    station_ids = set(station["id"] for station in stations)
    print(f"HCN stations in roster: {len(stations)}")

    with open(os.path.join(OUT_DIR, "stations.csv"), "w", newline="\n") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["id", "network", "coopid", "lat", "lon", "elev_m", "state", "name"],
            lineterminator="\n",
        )
        writer.writeheader()
        for station in sorted(stations, key=lambda s: s["id"]):
            writer.writerow(station)

    coverage_rows = []
    nparsed = 0
    with tarfile.open(tarball_path, "r:gz") as archive:
        for member in archive:
            if not member.isfile():
                continue
            filename = os.path.basename(member.name)
            if not filename.endswith(".dly"):
                continue
            station_id = filename[:-4]
            if station_id not in station_ids:
                continue
            text = archive.extractfile(member).read().decode("ascii")
            daily, counts = parse_dly_text(text)
            write_station_daily(os.path.join(daily_dir, station_id + ".csv"), daily)
            for (year, element), (ndays, nvalid) in sorted(counts.items()):
                coverage_rows.append(
                    [station_id, year, element, ndays, nvalid, f"{nvalid / ndays:.4f}"]
                )
            nparsed += 1
            if nparsed % 100 == 0:
                print(f"  parsed {nparsed} stations", file=sys.stderr)

    with open(os.path.join(OUT_DIR, "coverage.csv"), "w", newline="\n") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["id", "year", "element", "ndays", "nvalid", "fraction"])
        writer.writerows(coverage_rows)

    print(f"parsed {nparsed} station files")
    missing = station_ids - set(row[0] for row in coverage_rows)
    if missing:
        print(f"roster stations with no .dly in tarball: {len(missing)}")


if __name__ == "__main__":
    main()
