#!/bin/sh
# Spielt ./site und config/services.json in das Docker-Volume ein, aus dem das Dashboard ausgeliefert wird.
# Aufruf im Projektordner:  ./deploy.sh
# Grund für das Volume: Auf manchen NAS-Systemen (ACLs) kann der nginx-Worker nicht aus Home-Ordnern lesen, aus einem Volume schon.
# Änderungen an index.html/app.css/app.js/services.json sind danach sofort sichtbar (kein Neustart nötig);
# der Status-Dienst liest services.json bei jedem Durchlauf neu.
set -e
cd "$(dirname "$0")"
[ -f config/services.json ] || { echo "config/services.json fehlt: cp -r config.beispiel config und anpassen"; exit 1; }
docker volume inspect dashboard_site >/dev/null 2>&1 || { echo "Volume dashboard_site fehlt: erst 'docker compose up -d'"; exit 1; }
docker run --rm -v dashboard_site:/dst -v "$PWD/site":/src:ro -v "$PWD/config":/cfg:ro busybox sh -c 'rm -rf /dst/* && cp -r /src/. /dst/ && cp /cfg/services.json /dst/services.json && chmod -R a+rX /dst && ls -la /dst'
