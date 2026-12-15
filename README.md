# Teletherm

The Teletherm is the day of the year that is, on average, the hottest or the
coldest at a given place. It is not the solstice, it varies a great deal from
place to place, and it moves over time. This repository holds the data
pipeline, analysis, and website for teletherm.org.

Paper: Dodds, Mitchell, Reagan, and Danforth, "Tracking the Teletherms: The
spatiotemporal dynamics of the hottest and coldest days of the year," PLoS ONE
2016; [arXiv:1508.05938](https://arxiv.org/abs/1508.05938).

## Layout

```
data/        fetch and parse NOAA's daily temperature records
analysis/    compute Teletherms and build the JSON the site reads
site/        the static website (HTML, JS, and the generated data/)
figures/     MATLAB figure scripts for the paper
run_pipeline.sh   the whole thing, end to end
```

Generated data (`data/raw/`, `data/parsed/`, `site/data/`) is not committed;
it is rebuilt by the pipeline. Everything else is source.

## Data

Daily maximum and minimum temperatures for the 1,218 stations of the US
Historical Climatology Network, as carried in NOAA's GHCN-Daily archive and
served as the tarball `ghcnd_hcn.tar.gz` (note the underscore; NCEI's readme
says hyphen). Each monthly pull replaces the full period of record, so the
previous tarball is kept for diffing.

- `data/fetch_ghcnd_hcn.sh` downloads the tarball and the metadata files
  (`ghcnd-stations.txt`, `ghcnd-inventory.txt`, `mingle-list.txt`), skipping
  the tarball when NCEI's version string is unchanged. `--force` overrides.
- `data/parse_ghcnd_hcn.py` reads the tarball directly and writes
  `parsed/stations.csv`, one `parsed/daily/<id>.csv` per station in °F, and
  `parsed/coverage.csv` (station × year × element → fraction of error-free
  days, against the whole year). Values failing any GHCN quality check are
  treated as missing. The ~78 stations carried under WBAN (`USW…`) IDs get
  their Cooperative Observer IDs from the mingle list.

The `.dly` format is fixed-width: station ID (11), year (4), month (2),
element (4), then 31 × (value in tenths of °C (5), mflag, qflag, sflag).
Missing is −9999.

## Method

Implemented in `analysis/teletherm.py`, reproducing the 2015 MATLAB analysis.
Verified against the paper's figures station by station (Aberdeen, MS, 25-year
Summer Teletherm matches exactly).

For a window of W consecutive years ending in year y (W ∈ {10, 25, 33, 50}):

1. Mean daily maximum temperature for each calendar day across the years in
   the window (Feb 29 dropped, so every year has 365 days); mean daily minimum
   likewise but on July–June years, so winter is not split. Missing days are
   linearly interpolated.
2. Smooth with a Gaussian of width 15 days, MATLAB `gausswin(15, 2)`
   normalised to unit sum (σ = 3.5 days), applied circularly.
3. Summer Teletherm: day of the maximum of the smoothed TMAX curve. Winter
   Teletherm: day of the minimum of the smoothed TMIN curve, reported as a
   calendar day of year.
4. Teletherm period: the days whose smoothed temperature is within 2% of the
   curve's dynamic range of the extreme, reported as runs (a bimodal year can
   have two). Extent is the total number of such days.
5. A window is computed only when at least 80% of its day-cells have data
   (`WINDOW_RULE = "days"`). The alternative per-year rule is retained.
6. Incomplete final years (the current year, or the last year of a closed
   station) are dropped. Windows are always W consecutive calendar years;
   absent years are rows of missing data.

Also computed per station: a kernel-width sweep (1 to 31 days, odd) on the
most recent window of each length, with a stability score (smallest arc of
the year containing the Teletherms from widths ≥ 7); yearly coverage;
weekly coverage (52 weeks from Jan 1, week 52 having 8 days and, in leap
years, Feb 29 joining Feb 28's week).

Outputs: `site/data/stations/<id>.json` (one per station, ~70 KB) and
`site/data/summary.json` (station list with latest 25-year Teletherms, built
with a timestamp used for cache-busting).

Other builders in `analysis/`:

- `make_coverage_json.py` — `site/data/coverage.json` for the coverage map:
  per-station yearly coverage as hex strings, plus cleaned station names.
- `make_zips_json.py` — `site/data/zips.json` from the Census ZCTA gazetteer
  (download command in the docstring).
- `make_places_json.py` — `site/data/places.json` from the Census places
  gazetteer, so a typed town name finds nearby stations.

## Site

Static, no server. D3 from cdnjs; everything else is one file per page.

- `site/index.html` — station page. Opens on a random currently-reporting
  station at 25 years. Search by station name, town, or zip code; "Use my
  location"; window selector. Year clock (hidden on phones) with Teletherm
  spokes and period cones, following the pointer over the main figure. Main
  figure: years across, day of year up with the year wrapped at day 300 so
  winter and summer each sit whole, grey bars for periods, squares for
  Teletherms, dashed solstices. Temperature panels, kernel-width sweep panel,
  weekly coverage grid. URL hash carries station and window
  (`#USW00014742/25`), so every station view is a link.
- `site/coverage/index.html` — the lights map: which stations qualify for a
  Teletherm at each window length, year by year, with a draggable window on
  the national count curve.
- `site/about.html` — skeleton.

Design notes: laptop first, works on a phone; light and dark; reduced
motion respected; serif body (Iowan Old Style / Palatino stack), system
sans for data labels; amber for lit stations, orange for summer, blue for
winter.

## Running

On silk (RHEL 9, Python 3.12 via mise, numpy via `pip install --user`,
zsh in `~/bin` via micromamba):

```
cd ~/work/patterns/2026-11teletherm
./run_pipeline.sh            # fetch (if new), parse (if new), compute, publish
./run_pipeline.sh --force    # redo everything
```

Publishing is an `rsync --delete` of `site/` into `~/www/teletherm/`,
served at pdodds.w3.uvm.edu/teletherm/. Monthly cron:

```
30 3 15 * * cd $HOME/work/patterns/2026-11teletherm && $HOME/bin/zsh ./run_pipeline.sh >> pipeline.log 2>&1
```

From the Mac, `tsync` (an rsync of the source tree to silk, excluding
generated data) and `tsyncrun` (sync then run) are defined in `.zshrc.alias`.

Shell scripts use `#!/usr/bin/env zsh`. Where GNU and BSD tools differ
(`sed -i`, `stat`), scripts use the portable form.

## Data coverage, for the record

The network effectively begins in 1893 (370 stations; under 25 before 1890).
It peaks at 1,189 stations with ≥80% error-free TMAX in 1989 and has lost
roughly 15–20 stations a year since: 963 in 2012, 744 in 2025. The 2014
administrative end of USHCN as a network left no mark. Missing winter days
cluster at cold stations, which biases the mean daily minimum warm in exactly
the weeks that decide the Winter Teletherm; the weekly coverage grid shows
this per station.

## Plan

- Adaptive first sentence per station (switch / recent move / long drift /
  tug of war / stable / short record), computed in the pipeline.
- Location-first front page; random station becomes an explore button.
- Share cards (preview image per station).
- National maps of Teletherm date and shift; the coverage figure for the
  paper.
- Hibernate Teletherm party page ("your Winter Teletherm is in N days").
- World: `ghcnd_all.tar.gz`, inventory-based roster, hemisphere-aware year
  boundaries and wrap point, °C outside the US, world gazetteer.
- Paper: one global paper, with switching as the dynamical-systems core and
  the kernel-width stability score tested against switching rate.
