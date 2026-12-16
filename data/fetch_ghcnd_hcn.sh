#!/usr/bin/env zsh
## Fetch the GHCN-Daily HCN subset (all 1218 USHCN stations, full period of record)
## and the station metadata. Keeps the previous tarball for diffing.
## Run from the data/ directory.
##
## Skips the tarball download when NCEI's version string is unchanged since
## the last pull; ./fetch_ghcnd_hcn.sh --force downloads regardless.
##
## Scope: the file data/scope holds "hcn" (the 1218 US HCN stations, 300 MB
## tarball) or "world" (all of GHCN-Daily, 3.7 GB). Absent means hcn.
##
## Note: the tarball is ghcnd_hcn.tar.gz (underscore) on the server,
## despite the hyphenated name given in NCEI's readme.txt.

set -e

base="https://www.ncei.noaa.gov/pub/data/ghcn/daily"
stamp=$(date +%Y-%m-%d)
scope="hcn"
if [[ -f scope ]]
then
    scope=$(head -1 scope | tr -d " ")
fi
if [[ "$scope" == "world" ]]
then
    remote_name="ghcnd_all.tar.gz"
    min_bytes=2000000000
else
    remote_name="ghcnd_hcn.tar.gz"
    min_bytes=100000000
fi
tarball="raw/$remote_name"
force=0
if [[ "$1" == "--force" ]]
then
    force=1
fi

mkdir -p raw

## What version do we have, and what is NCEI serving?
have=""
if [[ -f raw/ghcnd-version.txt ]]
then
    have=$(head -1 raw/ghcnd-version.txt)
fi
curl -fsSL -o raw/ghcnd-version.new.txt "$base/ghcnd-version.txt"
want=$(head -1 raw/ghcnd-version.new.txt)

## The small metadata files are always refreshed.
curl -fsSL -o raw/ghcnd-stations.txt "$base/ghcnd-stations.txt"
curl -fsSL -o raw/ghcnd-inventory.txt "$base/ghcnd-inventory.txt"
curl -fsSL -o raw/mingle-list.txt "$base/mingle-list.txt"
curl -fsSL -o raw/ghcnd-countries.txt "$base/ghcnd-countries.txt"

if [[ $force -eq 0 && "$have" == "$want" && -f "$tarball" ]]
then
    rm raw/ghcnd-version.new.txt
    echo "up to date: $have"
    exit 0
fi

## Download to a .part file, resuming if an earlier attempt was cut off.
## -f fails on HTTP errors instead of saving the error page; -C - resumes;
## the retries cover dropped connections on the multi-gigabyte world file.
part="$tarball.part"
curl -fSL --no-progress-meter -C - --retry 8 --retry-delay 15 --retry-all-errors \
    -o "$part" "$base/$remote_name"

## Sanity check: anything well under the expected size is an error page.
## wc -c rather than stat: works on both GNU and BSD.
size=$(wc -c < "$part" | tr -d " ")
if (( size < min_bytes ))
then
    echo "error: $part is only $size bytes" >&2
    exit 1
fi

## Confirm it is a readable gzip tarball before replacing the previous one.
if ! tar -tzf "$part" > /dev/null
then
    echo "error: $part is not a complete tarball; rerun to resume" >&2
    exit 1
fi

## Keep the previous pull, then promote the new one.
if [[ -f "$tarball" ]]
then
    mv "$tarball" "raw/${remote_name%.tar.gz}.previous.tar.gz"
fi
mv "$part" "$tarball"

## Only now does the new version string become the current one.
mv raw/ghcnd-version.new.txt raw/ghcnd-version.txt

## Record what was pulled and when.
echo "$stamp $scope $size $want" >> raw/fetch-log.txt

echo "fetched: $want"
echo "tarball: $size bytes"
