#!/usr/bin/env zsh
## Full monthly pipeline: fetch, parse, compute, build site data, publish.
## Run from the project directory (the one holding data/ analysis/ site/).
## Steps whose inputs haven't changed are skipped; --force reruns them all.
##
## Cron on silk (bash, minimal PATH, so spell out zsh):
##   30 3 15 * * cd $HOME/work/patterns/2026-11teletherm && $HOME/bin/zsh ./run_pipeline.sh >> pipeline.log 2>&1

set -e

export PATH="$HOME/bin:$HOME/.local/bin:$PATH"
webroot="$HOME/www/teletherm"
force="$1"

echo "==== $(date) pipeline start"

cd data
./fetch_ghcnd_hcn.sh $force
have=$(head -1 raw/ghcnd-version.txt)
parsed=""
if [[ -f parsed/ghcnd-version.txt ]]
then
    parsed=$(head -1 parsed/ghcnd-version.txt)
fi
if [[ "$force" == "--force" || "$have" != "$parsed" ]]
then
    python3 parse_ghcnd_hcn.py
    cp raw/ghcnd-version.txt parsed/ghcnd-version.txt
else
    echo "parsed data already matches $have; skipping parse"
fi
cd ..

cd analysis
python3 make_coverage_json.py
python3 teletherm.py
python3 make_maps_json.py
if [[ -f ../data/raw/zcta_gazetteer.zip ]]
then
    python3 make_zips_json.py
fi
if [[ -f ../data/raw/places_gazetteer.zip ]]
then
    python3 make_places_json.py
fi
cd ..

if [[ -d "$webroot" ]]
then
    rsync -a --delete site/ "$webroot/"
    echo "published to $webroot"
fi

echo "==== $(date) pipeline done"
