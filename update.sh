#!/usr/bin/env zsh
## One command to bring this machine level with GitHub.
##
##   On the Mac:   commit any local changes and push.
##   On silk:      pull, rebuild what the pull changed, publish the site.
##
## Usage:
##   ./update.sh                 Mac: commit+push with a generic message; silk: pull and deploy
##   ./update.sh "message"       Mac: commit with this message, then push
##   ./update.sh --full          silk: also rerun the parse (needed after parse_ghcnd_hcn.py changes)
##
## Which machine: silk is the one with ~/www/teletherm; everything else is treated as the Mac.

set -e

cd "$(dirname "$0")"
export PATH="$HOME/bin:$HOME/.local/bin:$PATH"
webroot="$HOME/www/teletherm"

if [[ -d "$webroot" ]]
then
    ## ---------------- silk: pull and deploy ----------------
    before=$(git rev-parse HEAD)
    git pull --ff-only
    after=$(git rev-parse HEAD)
    changed=$(git diff --name-only "$before" "$after")

    if [[ "$1" == "--full" ]] || print -r -- "$changed" | grep -q '^data/'
    then
        echo "parse scripts changed: reparsing"
        (cd data && python3 parse_ghcnd_hcn.py)
        cp data/raw/ghcnd-version.txt data/parsed/ghcnd-version.txt
        changed="analysis/"
    fi

    cd analysis
    if print -r -- "$changed" | grep -q 'analysis/make_coverage_json.py\|^data/\|analysis/$'
    then
        python3 make_coverage_json.py
    fi
    if print -r -- "$changed" | grep -q 'analysis/teletherm.py\|^data/\|analysis/$'
    then
        python3 teletherm.py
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

    rsync -a --delete site/ "$webroot/"
    echo "deployed $(git rev-parse --short HEAD) to $webroot"
else
    ## ---------------- Mac: commit and push ----------------
    message="${1:-Update}"
    if [[ -n "$(git status --porcelain)" ]]
    then
        git add -A
        git commit -m "$message"
    else
        echo "nothing to commit"
    fi
    git push
    echo "pushed $(git rev-parse --short HEAD)"
fi
