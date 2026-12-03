#!/bin/sh
# Spielt ./site in das Docker-Volume ein, aus dem nginx die Seite ausliefert (manche NAS-Systeme sperren Home-Ordner für den Worker).
# Aufruf im Projektordner:  ./deploy.sh      (nach `docker compose up -d`; danach sind Änderungen an ./site sofort sichtbar)
set -e
cd "$(dirname "$0")"
docker volume inspect lagebild_site >/dev/null 2>&1 || { echo "Volume lagebild_site fehlt: erst 'docker compose up -d'"; exit 1; }
docker run --rm -v lagebild_site:/dst -v "$PWD/site":/src:ro busybox sh -c 'rm -rf /dst/* && cp -r /src/. /dst/ && chmod -R a+rX /dst && ls /dst'
