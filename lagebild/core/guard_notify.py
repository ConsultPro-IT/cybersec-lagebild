"""Waechter: Meldekanal Telegram.

Ohne Konfigurationsdatei (/data/guard/telegram.json mit bot_token und chat_id, vom Betreiber selbst angelegt) bleibt der Melder aus und
meldet das in der Ansicht. Die Zugangsdaten stehen nie im Code, nie in der Datenbank und nie im Protokoll. Nachrichten nennen keine Adressen
oder Hostnamen, nur Komponente, Befund und Empfehlung; Details stehen im Lagebild.
"""
import json
import os
import time
import urllib.request

from common import clean_text


def telegram_send(token, chat_id, text, timeout=20):
    url = "https://api.telegram.org/bot%s/sendMessage" % token
    body = json.dumps({"chat_id": chat_id, "text": text, "disable_web_page_preview": True}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "User-Agent": "heimnetz-waechter/1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read())
    return bool(d.get("ok"))


class Notifier:
    def __init__(self, path, sender=telegram_send, clock=time.time):
        self.path, self.sender, self.clock = path, sender, clock
        self.last_error = None

    def config(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                c = json.load(f)
            if isinstance(c.get("bot_token"), str) and c.get("chat_id") not in (None, ""):
                return c
        except (OSError, ValueError):
            pass
        return None

    @property
    def enabled(self):
        return self.config() is not None

    def send(self, text):
        c = self.config()
        if not c:
            return False
        try:
            ok = self.sender(c["bot_token"], c["chat_id"], clean_text_block(text, 900))
            self.last_error = None if ok else "Telegram hat die Nachricht abgelehnt"
            return ok
        except Exception as e:  # noqa: BLE001
            # Token steht in der URL der Fehlermeldung: nur den Typ merken
            self.last_error = type(e).__name__
            return False


def clean_text_block(t, n):
    lines = [clean_text(x, 300) for x in str(t).split("\n")]
    out = "\n".join(l for l in lines if l)
    return out if len(out) <= n else out[: n - 1] + "…"


def message_crit(f, llm):
    lines = ["Lagebild · Sicherheit (kritisch)", f["titel"]]
    if f["kev"]:
        lines.append("Wird nachweislich ausgenutzt (CISA KEV).")
    if llm:
        txt = {"ja": "Betrifft den Betrieb.", "wahrscheinlich_nein": "Wahrscheinlich nicht betroffen: " + (llm.get("bedingung") or ""), "unklar": "Betroffenheit unklar."}[llm["betroffen"]]
        lines.append(txt)
        if llm.get("schritte"):
            lines.append("Empfehlung: " + llm["schritte"][0])
    elif f.get("fixed"):
        lines.append("Behoben in %s." % f["fixed"])
    lines.append("Details im Lagebild unter „Sicherheit“.")
    return "\n".join(lines)


def message_digest(items):
    lines = ["Lagebild · Sicherheit: %d neue Warnung(en)" % len(items)]
    for f, llm in items[:6]:
        lines.append("- " + f["titel"][:120])
    if len(items) > 6:
        lines.append("… und %d weitere" % (len(items) - 6))
    lines.append("Details im Lagebild unter „Sicherheit“.")
    return "\n".join(lines)
