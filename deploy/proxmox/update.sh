#!/bin/sh
# Brings the copy on this server up to date with main on GitHub. Run by the visit-joburg-update timer.
set -eu
cd /srv/visit-joburg
git fetch --quiet --depth 1 origin main
[ "$(git rev-parse HEAD)" = "$(git rev-parse FETCH_HEAD)" ] && exit 0
git reset --quiet --hard FETCH_HEAD
echo "updated to $(git log -1 --format='%h %s')"
