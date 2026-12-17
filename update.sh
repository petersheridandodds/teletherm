#!/usr/bin/env zsh
## Bring this machine level with GitHub. Nothing is committed from here.
##
##   Mac:   pull.
##   silk:  pull, rebuild what the pull changed, publish the site.
##
## Usage:
##   ./update.sh           pull (and, on silk, deploy)
##   ./update.sh --full    silk: also rerun the parse and everything after it
##
## silk is recognised by ~/www/teletherm; any other machine just pulls.

set -e

cd "$(dirname "$0")"
export PATH="$HOME/bin:$HOME/.local/bin:$PATH"
webroot="$HOME/www/teletherm"

## Local edits would block a fast-forward pull; say so rather than guess.
if [[ -n "$(git status --porcelain --untracked-files=no)" ]]
then
    echo "local changes present; not pulling over them:" >&2
    git status --short --untracked-files=no >&2
    echo "stash or discard them (git stash / git checkout -- <file>) and rerun" >&2
    exit 1
fi

before=$(git rev-parse HEAD)
git pull --ff-only
after=$(git rev-parse HEAD)

## If the pull changed this script, run the new one instead of the rest of this one.
if [[ -z "$UPDATE_SH_REEXEC" ]] && git diff --name-only "$before" "$after" | grep -q '^update.sh$'
then
    echo "update.sh changed: rerunning the new version"
    UPDATE_SH_REEXEC=1 exec "$0" "$@"
fi

if [[ ! -d "$webroot" ]]
then
    echo "up to date at $(git rev-parse --short HEAD)"
    exit 0
fi

## ---------------- silk: rebuild and deploy ----------------
changed=$(git diff --name-only "$before" "$after")

if [[ "$1" == "--full" ]] || print -r -- "$changed" | grep -q '^data/'
then
    echo "parse scripts changed: reparsing (long step; if this is a live SSH session, consider: nohup ./update.sh > update.log 2>&1 &)"
    (cd data && python3 parse_ghcnd_hcn.py)
    cp data/raw/ghcnd-version.txt data/parsed/ghcnd-version.txt
    changed="analysis/"
fi

cd analysis
if print -r -- "$changed" | grep -q 'analysis/make_coverage_json.py\|^analysis/$'
then
    python3 make_coverage_json.py
fi
if print -r -- "$changed" | grep -q 'analysis/teletherm.py\|^analysis/$'
then
    echo "recomputing Teletherms (long step)"
    python3 teletherm.py
fi
if print -r -- "$changed" | grep -q 'analysis/teletherm.py\|analysis/make_maps_json.py\|^analysis/$' || [[ ! -d ../site/data/maps ]]
then
    python3 make_maps_json.py
fi
if [[ -f ../data/raw/zcta_gazetteer.zip && ! -f ../site/data/zips.json ]]
then
    python3 make_zips_json.py
fi
if [[ -f ../data/raw/places_gazetteer.zip && ! -f ../site/data/places.json ]]
then
    python3 make_places_json.py
fi
cd ..

mkdir -p site/data
printf '{"commit":"%s","deployed":"%s"}\n' "$(git rev-parse --short HEAD)" "$(date '+%Y-%m-%d %H:%M %Z')" > site/data/version.json
rsync -a --delete site/ "$webroot/"
echo "deployed $(git rev-parse --short HEAD) to $webroot"
