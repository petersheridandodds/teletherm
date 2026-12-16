#!/usr/bin/env zsh
## Fetch the GHCN-Daily HCN subset (all 1218 USHCN stations, full period of record)
## and the station metadata. Keeps the previous tarball for diffing.
## Run from the data/ directory.
##
## Skips the tarball download when NCEI's version string is unchanged since
## the last pull; ./fetch_ghcnd_hcn.sh --force downloads regardless.
##
## Note: the tarball is ghcnd_hcn.tar.gz (underscore) on the server,
## despite the hyphenated name given in NCEI's readme.txt.

set -e

base="https://www.ncei.noaa.gov/pub/data/ghcn/daily"
stamp=$(date +%Y-%m-%d)
tarball="raw/ghcnd_hcn.tar.gz"
min_bytes=100000000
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

## Keep the previous pull.
if [[ -f "$tarball" ]]
then
    mv "$tarball" raw/ghcnd_hcn.previous.tar.gz
fi

## -f makes curl fail on HTTP errors instead of saving the error page.
curl -fSL -o "$tarball" "$base/ghcnd_hcn.tar.gz"

## Sanity check: the tarball is ~300 MB; anything small is an error page.
## wc -c rather than stat: works on both GNU and BSD.
size=$(wc -c < "$tarball" | tr -d " ")
if (( size < min_bytes ))
then
    echo "error: $tarball is only $size bytes" >&2
    exit 1
fi

## Confirm it is a readable gzip tarball.
tar -tzf "$tarball" > /dev/null

## Only now does the new version string become the current one.
mv raw/ghcnd-version.new.txt raw/ghcnd-version.txt

## Record what was pulled and when.
echo "$stamp $size $want" >> raw/fetch-log.txt

echo "fetched: $want"
echo "tarball: $size bytes"
