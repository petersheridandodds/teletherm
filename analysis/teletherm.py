#!/usr/bin/env python3
"""
Compute Teletherms for every HCN station over sliding windows of years and
write one JSON file per station for the website, plus a national summary.

Method (after Dodds et al., "Tracking the Teletherms", arXiv:1508.05938):

  1. For a window of W consecutive years ending in year y, take every
     calendar day's mean daily maximum temperature (for the Summer Teletherm)
     and mean daily minimum temperature (for the Winter Teletherm) across the
     years in the window.  Feb 29 is dropped so every year has 365 days.
     The season whose extreme falls near New Year is analysed on July-June
     years so it is not split: in the northern hemisphere that is winter
     (TMIN), in the southern hemisphere summer (TMAX).  A W-year July-June
     window ending in y runs from July of year y-W to June of year y.
  2. Smooth the 365-day mean curve with a Gaussian window of width
     SMOOTH_DAYS (MATLAB gausswin(N, alpha=2): sigma = (N-1)/4), applied
     circularly around the year.
  3. The Summer Teletherm is the day of the maximum of the smoothed TMAX
     curve; the Winter Teletherm the day of the minimum of the smoothed TMIN
     curve.  The Teletherm temperature is the smoothed value there.
  4. The Teletherm period is the set of days whose smoothed temperature lies
     within PERIOD_FRACTION of the curve's dynamic range of the extreme.
     Reported as runs of consecutive days (circular), so a bimodal year can
     have two periods.
  5. A window is only computed if enough of its years are good: a year is
     good when at least GOOD_DAY_FRACTION of its days have error-free data
     for the element in question, and the window needs at least
     GOOD_YEAR_FRACTION of its years good.

Reads (from ../data/parsed/): stations.csv, daily/<id>.csv
Writes: ../site/data/stations/<id>.json
        ../site/data/summary.json

Usage (from analysis/):
    python3 teletherm.py            all stations
    python3 teletherm.py USW00014742 ...   just these
"""

import calendar
import csv
import datetime
import json
import multiprocessing
import os
import sys
import warnings

import numpy as np

from make_coverage_json import clean_station_name

PARSED_DIR = os.path.join("..", "data", "parsed")
RAW_DIR = os.path.join("..", "data", "raw")
SITE_DATA_DIR = os.path.join("..", "site", "data")

WINDOWS = (10, 25, 33, 50)
SMOOTH_DAYS = 15
## Kernel-width sweep for the robustness panel: the Teletherm recomputed for
## each width on the most recent window of each length (paper Figs. 2-3)
SWEEP_WIDTHS = tuple(range(1, 32, 2))
SMOOTH_ALPHA = 2.0
PERIOD_FRACTION = 0.02
GOOD_DAY_FRACTION = 0.80
GOOD_YEAR_FRACTION = 0.80
## Window eligibility rule:
##   "days"  - the window counts when at least WINDOW_DAY_FRACTION of all its
##             days (W * 365) have data; the per-day mean uses every year with
##             data on that day.  Matches the 2015 figures (Aberdeen 1891-1915).
##   "years" - the window counts when at least GOOD_YEAR_FRACTION of its years
##             are good, a good year having GOOD_DAY_FRACTION of its days; only
##             good years enter the mean.
WINDOW_RULE = "days"
WINDOW_DAY_FRACTION = 0.80
DAYS = 365

MONTH_STARTS = np.cumsum([0, 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])


def day_of_year(month, day):
    """1-based day of year in a 365-day year; Feb 29 returns 0 (dropped)."""
    if month == 2 and day == 29:
        return 0
    return int(MONTH_STARTS[month - 1]) + day


def gaussian_window(ndays, alpha):
    """MATLAB gausswin(N, alpha), normalised to unit sum."""
    if ndays <= 1:
        return np.array([1.0])
    n = np.arange(ndays) - (ndays - 1) / 2.0
    sigma = (ndays - 1) / (2.0 * alpha)
    w = np.exp(-0.5 * (n / sigma) ** 2)
    return w / w.sum()


def circular_smooth(values, window):
    half = len(window) // 2
    if half == 0:
        return values.copy()
    padded = np.concatenate([values[-half:], values, values[:half]])
    return np.convolve(padded, window, mode="valid")


WEEKS = 52


def week_of_year(year, month, day):
    """
    1-based week of the year for the coverage grid.  Weeks are 7 days from
    Jan 1, except that week 52 takes days 358-365 (8 days) and, in a leap
    year, Feb 29 joins Feb 28's week (so that week has 8 days too).
    """
    doy_365 = day_of_year(month, day)
    if doy_365 == 0:
        doy_365 = day_of_year(2, 28)
    return min(WEEKS, (doy_365 - 1) // 7 + 1)


def days_in_week(year, week):
    if week == WEEKS:
        return 8
    if week == week_of_year(year, 2, 28) and calendar.isleap(year):
        return 8
    return 7


def load_station_daily(path):
    """
    Return (years, tmax, tmin, weekly): years is the full calendar-year
    range, tmax/tmin are arrays shaped (nyears, 365) with NaN for missing,
    and weekly is {"tmax": [...], "tmin": [...], "both": [...]} with one
    52-character hex string per year giving each week's fraction of days
    present ("both": days with an error-free high and low).
    """
    rows = []
    with open(path, newline="") as handle:
        reader = csv.reader(handle)
        next(reader)
        for row in reader:
            rows.append(row)
    if not rows:
        return None
    ## the calendar year in progress is never complete, however many rows it
    ## has (GHCN writes a slot for every day of a month once the month begins)
    current_year = datetime.date.today().year
    rows = [r for r in rows if int(r[0]) < current_year]
    if not rows:
        return None
    years = sorted(set(int(r[0]) for r in rows))
    ## drop an incomplete final year: the year a closed station stopped
    ## partway through
    last_year = years[-1]
    rows_in_last = sum(1 for r in rows if int(r[0]) == last_year)
    if rows_in_last < DAYS:
        years = years[:-1]
        rows = [r for r in rows if int(r[0]) != last_year]
    if not years:
        return None
    ## every calendar year from first to last, so a W-year window is always
    ## W consecutive years; a year with no rows at all is a row of NaN
    years = list(range(years[0], years[-1] + 1))
    index = {y: i for i, y in enumerate(years)}
    tmax = np.full((len(years), DAYS), np.nan)
    tmin = np.full((len(years), DAYS), np.nan)
    weekly_valid = {"tmax": np.zeros((len(years), WEEKS), dtype=int),
                    "tmin": np.zeros((len(years), WEEKS), dtype=int),
                    "both": np.zeros((len(years), WEEKS), dtype=int)}
    for year_text, month_text, day_text, tmax_text, tmin_text in rows:
        year = int(year_text)
        if year not in index:
            continue
        i = index[year]
        week = week_of_year(year, int(month_text), int(day_text))
        if tmax_text != "":
            weekly_valid["tmax"][i, week - 1] += 1
        if tmin_text != "":
            weekly_valid["tmin"][i, week - 1] += 1
        if tmax_text != "" and tmin_text != "":
            weekly_valid["both"][i, week - 1] += 1
        doy = day_of_year(int(month_text), int(day_text))
        if doy == 0:
            continue
        if tmax_text != "":
            tmax[i, doy - 1] = float(tmax_text)
        if tmin_text != "":
            tmin[i, doy - 1] = float(tmin_text)
    weekly = {"tmax": [], "tmin": [], "both": []}
    for element in ("tmax", "tmin", "both"):
        for i, year in enumerate(years):
            chars = []
            for week in range(1, WEEKS + 1):
                fraction = weekly_valid[element][i, week - 1] / days_in_week(year, week)
                chars.append("0123456789abcdef"[min(15, int(round(fraction * 15)))])
            weekly[element].append("".join(chars))
    return np.array(years), tmax, tmin, weekly


def july_june_years(years, values):
    """
    Rearrange calendar-year rows into July-June rows.  Row i, labelled with
    wrapped year years[i] + 1, holds July-December of years[i] followed by
    January-June of years[i] + 1.  The last row has no January-June half.
    Returns (wrapped_years, values_shifted).
    """
    july1 = int(MONTH_STARTS[6])  # index of July 1 (0-based: 181)
    wrapped_years = years + 1
    shifted = np.full_like(values, np.nan)
    shifted[:, : DAYS - july1] = values[:, july1:]
    shifted[:-1, DAYS - july1 :] = values[1:, :july1]
    return wrapped_years, shifted


def periods_from_mask(mask):
    """Runs of True in a circular boolean array, as (start_day, end_day) 1-based."""
    n = len(mask)
    if mask.all():
        return [[1, n]]
    if not mask.any():
        return []
    ## rotate so we start on a False
    first_false = int(np.argmin(mask))
    rolled = np.roll(mask, -first_false)
    runs = []
    in_run = False
    for k in range(n):
        if rolled[k] and not in_run:
            start = k
            in_run = True
        elif not rolled[k] and in_run:
            runs.append((start, k - 1))
            in_run = False
    if in_run:
        runs.append((start, n - 1))
    out = []
    for start, end in runs:
        a = (start + first_false) % n + 1
        b = (end + first_false) % n + 1
        out.append([a, b])
    return out


def window_mean_curve(rows):
    """
    rows: (W, 365) array for the years in the window.
    Returns the 365-day mean curve (gaps interpolated) or None if coverage
    is insufficient.
    """
    present = np.isfinite(rows)
    good_days = present.sum(axis=1) / DAYS
    good_years = good_days >= GOOD_DAY_FRACTION
    nyears = rows.shape[0]
    if WINDOW_RULE == "days":
        if present.sum() < WINDOW_DAY_FRACTION * nyears * DAYS:
            return None
        use_rows = rows
    else:
        if good_years.sum() < np.ceil(GOOD_YEAR_FRACTION * nyears - 1e-9):
            return None
        use_rows = rows[good_years]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        mean_curve = np.nanmean(use_rows, axis=0)
    if np.isnan(mean_curve).any():
        ## fill isolated empty calendar days by circular interpolation
        idx = np.arange(DAYS)
        ok = np.isfinite(mean_curve)
        mean_curve = np.interp(idx, idx[ok], mean_curve[ok], period=DAYS)
    return mean_curve, int(good_years.sum())


def extreme_from_curve(mean_curve, smoother, want_max):
    """Smooth a mean curve and locate the Teletherm, its period, and extent."""
    smooth = circular_smooth(mean_curve, smoother)
    lo = float(smooth.min())
    hi = float(smooth.max())
    span = hi - lo
    if want_max:
        day = int(np.argmax(smooth)) + 1
        temp = hi
        mask = smooth >= hi - PERIOD_FRACTION * span
    else:
        day = int(np.argmin(smooth)) + 1
        temp = lo
        mask = smooth <= lo + PERIOD_FRACTION * span
    periods = periods_from_mask(mask)
    extent = int(mask.sum())
    return {
        "d": day,
        "t": round(temp, 1),
        "m": round(float(smooth.mean()), 1),
        "p": periods,
        "e": extent,
        "curve": smooth,
    }


def window_teletherm(rows, smoother, want_max):
    """Combined: None if coverage is insufficient, else the Teletherm record."""
    found = window_mean_curve(rows)
    if found is None:
        return None
    mean_curve, ngood = found
    record = extreme_from_curve(mean_curve, smoother, want_max)
    record["n"] = ngood
    record["mean_curve"] = mean_curve
    return record


def circular_spread(days):
    """Smallest arc, in days, containing all the given days of the year."""
    pts = sorted(set(days))
    if len(pts) < 2:
        return 0
    gaps = [pts[i + 1] - pts[i] for i in range(len(pts) - 1)]
    gaps.append(pts[0] + DAYS - pts[-1])
    return DAYS - max(gaps)


def kernel_sweep(summer_mean, winter_mean, summer_wrapped=False, winter_wrapped=True):
    """
    Teletherm day for each kernel width, on the latest window's mean curves.
    Days are reported in calendar day-of-year whichever season was analysed
    on July-June years.  Also a stability score: the spread of days over
    widths of 7 and above, where the choice of kernel should no longer
    matter much.
    """
    july1 = int(MONTH_STARTS[6])
    summer_days = []
    winter_days = []
    for width in SWEEP_WIDTHS:
        smoother = gaussian_window(width, SMOOTH_ALPHA)
        s = extreme_from_curve(summer_mean, smoother, True)
        w = extreme_from_curve(winter_mean, smoother, False)
        summer_days.append((s["d"] - 1 + july1) % DAYS + 1 if summer_wrapped else s["d"])
        winter_days.append((w["d"] - 1 + july1) % DAYS + 1 if winter_wrapped else w["d"])
    settled = [i for i, width in enumerate(SWEEP_WIDTHS) if width >= 7]
    return {
        "widths": list(SWEEP_WIDTHS),
        "s": summer_days,
        "w": winter_days,
        "spread_s": circular_spread([summer_days[i] for i in settled]),
        "spread_w": circular_spread([winter_days[i] for i in settled]),
    }


def coverage_hex(values):
    """One hex digit per year: fraction of days with data, in sixteenths."""
    fractions = np.isfinite(values).sum(axis=1) / DAYS
    return "".join("0123456789abcdef"[int(round(f * 15))] for f in fractions)


def compute_station(station, years, tmax, tmin, smoother, weekly=None):
    southern = float(station["lat"]) < 0
    ## the season that straddles New Year is analysed on July-June years
    if southern:
        summer_rows_all = july_june_years(years, tmax)[1]
        summer_wrapped = True
        winter_rows_all = tmin
        winter_wrapped = False
    else:
        summer_rows_all = tmax
        summer_wrapped = False
        winter_rows_all = july_june_years(years, tmin)[1]
        winter_wrapped = True
    wrapped_years = years + 1
    out = {
        "id": station["id"],
        "country": station.get("country", station["id"][0:2]),
        "hemisphere": "S" if southern else "N",
        "coop": station["coopid"],
        "name": clean_station_name(station["name"]),
        "state": station["state"],
        "lat": float(station["lat"]),
        "lon": float(station["lon"]),
        "year0": int(years[0]),
        "year1": int(years[-1]),
        "params": {
            "smooth_days": SMOOTH_DAYS,
            "period_fraction": PERIOD_FRACTION,
            "window_rule": WINDOW_RULE,
            "window_day_fraction": WINDOW_DAY_FRACTION,
            "good_day_fraction": GOOD_DAY_FRACTION,
            "good_year_fraction": GOOD_YEAR_FRACTION,
        },
        "windows": {},
        "curves": {},
        "sweep": {},
        "coverage": {
            "tmax": coverage_hex(tmax),
            "tmin": coverage_hex(tmin),
        },
        "coverage_weekly": weekly,
    }
    for W in WINDOWS:
        summer = []
        winter = []
        latest_curves = None
        latest_means = None
        for end_index in range(W - 1, len(years)):
            end_year = int(years[end_index])

            def season_record(rows_all, wrapped, want_max):
                """Teletherm record for this window, or None; days in calendar day-of-year."""
                if wrapped:
                    wi = np.where(wrapped_years == end_year)[0]
                    if len(wi) != 1 or wi[0] - W + 1 < 0:
                        return None
                    rows = rows_all[wi[0] - W + 1 : wi[0] + 1]
                else:
                    rows = rows_all[end_index - W + 1 : end_index + 1]
                found = window_teletherm(rows, smoother, want_max)
                if found is None:
                    return None
                if wrapped:
                    july1 = int(MONTH_STARTS[6])
                    found["d"] = (found["d"] - 1 + july1) % DAYS + 1
                    found["p"] = [[(a - 1 + july1) % DAYS + 1, (b - 1 + july1) % DAYS + 1] for a, b in found["p"]]
                    found["curve"] = np.roll(found["curve"], july1)
                return found

            s = season_record(summer_rows_all, summer_wrapped, True)
            w = season_record(winter_rows_all, winter_wrapped, False)
            if s is None and w is None:
                continue
            record_s = None
            record_w = None
            if s is not None:
                record_s = {k: v for k, v in s.items() if k not in ("curve", "mean_curve")}
            if w is not None:
                record_w = {k: v for k, v in w.items() if k not in ("curve", "mean_curve")}
            summer.append({"y": end_year, "s": record_s})
            winter.append({"y": end_year, "w": record_w})
            if s is not None and w is not None:
                latest_curves = (s["curve"], w["curve"])
                latest_means = (s["mean_curve"], w["mean_curve"], summer_wrapped, winter_wrapped)
        merged = []
        for rs, rw in zip(summer, winter):
            merged.append({"y": rs["y"], "s": rs["s"], "w": rw["w"]})
        out["windows"][str(W)] = merged
        if latest_curves is not None:
            out["curves"][str(W)] = {
                "tmax": [round(float(v), 1) for v in latest_curves[0]],
                "tmin": [round(float(v), 1) for v in latest_curves[1]],
            }
        if latest_means is not None:
            out["sweep"][str(W)] = kernel_sweep(latest_means[0], latest_means[1], latest_means[2], latest_means[3])
    return out


WORKER_SMOOTHER = None


def init_worker(smoother):
    global WORKER_SMOOTHER
    WORKER_SMOOTHER = smoother


def process_station(args):
    """Worker: compute one station, write its JSON, return its summary entry."""
    station, out_dir = args
    loaded = load_station_daily(os.path.join(PARSED_DIR, "daily", station["id"] + ".csv"))
    if loaded is None:
        return None
    years, tmax, tmin, weekly = loaded
    result = compute_station(station, years, tmax, tmin, WORKER_SMOOTHER, weekly)
    with open(os.path.join(out_dir, station["id"] + ".json"), "w", newline="\n") as handle:
        json.dump(result, handle, separators=(",", ":"))
        handle.write("\n")
    latest = None
    for rec in reversed(result["windows"].get("25", [])):
        if rec["s"] is not None and rec["w"] is not None:
            latest = rec
            break
    return {
        "id": station["id"],
        "country": result["country"],
        "h": result["hemisphere"],
        "name": result["name"],
        "state": station["state"],
        "lat": result["lat"],
        "lon": result["lon"],
        "year0": result["year0"],
        "year1": result["year1"],
        "latest25": None
        if latest is None
        else {
            "y": latest["y"],
            "sd": latest["s"]["d"],
            "st": latest["s"]["t"],
            "wd": latest["w"]["d"],
            "wt": latest["w"]["t"],
        },
    }


def main():
    only = set(sys.argv[1:])
    stations = []
    with open(os.path.join(PARSED_DIR, "stations.csv"), newline="") as handle:
        for row in csv.DictReader(handle):
            if not only or row["id"] in only:
                stations.append(row)
    smoother = gaussian_window(SMOOTH_DAYS, SMOOTH_ALPHA)
    out_dir = os.path.join(SITE_DATA_DIR, "stations")
    os.makedirs(out_dir, exist_ok=True)

    summary = {
        "built": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "stations": [],
    }
    workers = max(1, (os.cpu_count() or 2) - 1)
    jobs = [(station, out_dir) for station in stations]
    done = 0
    with multiprocessing.Pool(workers, initializer=init_worker, initargs=(smoother,)) as pool:
        for entry in pool.imap(process_station, jobs, chunksize=4):
            if entry is not None:
                summary["stations"].append(entry)
            done += 1
            if done % 500 == 0:
                print(f"  {done} stations", file=sys.stderr)

    with open(os.path.join(SITE_DATA_DIR, "summary.json"), "w", newline="\n") as handle:
        json.dump(summary, handle, separators=(",", ":"))
        handle.write("\n")
    print(f"wrote {len(summary['stations'])} station files and summary.json")


if __name__ == "__main__":
    main()
