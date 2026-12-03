#!/bin/sh
# Legt den Zugang für den WLAN-Dienst ab: config/omada.env (nur für den Benutzer lesbar, Rechte 600).
# Das Secret wird beim Tippen nicht angezeigt und taucht in keiner Befehlszeile und in keinem Chat auf.
# Vorher im Omada-Controller einen Open-API-Zugang im Client-Modus mit der Rolle Viewer (nur lesen) anlegen.
# Aufruf im Projektordner:  sh ./omada_zugang.sh
set -e
cd "$(dirname "$0")"
mkdir -p config
printf 'Client-ID: '; read -r cid
printf 'Client-Secret (wird nicht angezeigt): '; stty -echo; read -r sec; stty echo; printf '\n'
[ -n "$cid" ] && [ -n "$sec" ] || { echo "Beides ist nötig, abgebrochen."; exit 1; }
umask 077
printf 'OMADA_CLIENT_ID=%s\nOMADA_CLIENT_SECRET=%s\n' "$cid" "$sec" > config/omada.env
chmod 600 config/omada.env
echo "Geschrieben: config/omada.env (Rechte 600). Nicht ins Repository einchecken."
