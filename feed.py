"""
Bindeglied Suche -> Clips (25.12.2026). Cron alle 30 min auf dem Homelab.

Sucht in den YouTube-Feeds der Kanaele nach neuen GTA-Videos und legt fuer
jedes einen Auftrag an, genau wie bot.py bei einem Link von Leif. Den Rest
(laden, schneiden, per Telegram schicken, loeschen) macht worker.py.

  python feed.py --probe       nur anzeigen, nichts anlegen
  python feed.py --einrichten  Cron-Zeile eintragen (einmalig)
  python feed.py               normaler Lauf

Der erste normale Lauf merkt sich nur, was schon da ist.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

from gaming import BASIS, BERLIN, jobs, job_speichern, melden, neuer_job, youtube_gesperrt

# Nur Kanaele eintragen, die Clips ihrer Videos erlauben.
# Auskommentieren mit # schaltet einen Kanal ab.
KANAELE = {
    "UCOzqhzAIw4JTJIMkDTfLnkg": "Paluten",
    "UCYJ61XIK64sp6ZFFS8sctxw": "Gronkh",
    "UCv9yHl2ErwPpPHyfEIJbA7w": "GronkhTV",
    "UCmxc6kXbU1J-0pR2F3wIx9A": "LUCA",
    "UCaR5mgH9aZkswPQtjZ4DktA": "iCrimax",
    "UCfWtqPyBMG_7i33OeeNsZZw": "GermanLetsPlay",
    "UC2Yo5HbL-A7uoYvcl7pl7Jg": "rewinside",
    "UCQ_hHJ0uTbzFLHrk1XHGXtw": "Standart Skill",
    "UCbXZYanZEfJ1xzwFcBOGm3Q": "AviveHD",
    "UC9YTp5M6yYgSd6t0SeL2GQw": "HandOfBlood",
    "UCCJ-NJtqLQRxuaxHZA9q6zg": "HandOfUncut",
    "UC6Gc4KQ1ueDnh8x7plaAD3w": "Trymacs",
    "UCdo4IIRJlEaln7ZHZHzFNIw": "Arazhul",
    "UCppK6hGo5L-dmrryG5T0K0Q": "SpontanaBlack",
    "UCpAMOlA_0hFXopIxMq8ar0w": "MontanaBlack",
    # "UCxplmGnUKD3oBj6mNghgV0g": "MontanaBlack Uncut",
    "UCyRgnhPqL5rm9FShbNZ_zYw": "LukasBS",
    "UCqwGaUvq_l0RKszeHhZ5leA": "PietSmiet",
    "UC3wla9xMoxDu7MIZImad1kQ": "PietSmietTV",
    "UCgZpwegd4AdDlZNrIamIgRw": "BastiGHG",
    "UC9CdzSPg2DuZ2YSaflng3Hw": "Benx",
    "UCJs1mfRk0orBF9twGXaZA2w": "Zombey",
    "UCXGPGV90SPduyn9LVX9s7Kw": "Domtendo",
    "UCtckLvYloMnsey8E5qTwWwA": "Knossi",
    "UC0m40b5CPcB801gVEz25WuQ": "Gnu",
    "UCDmbhGe7-wC1a55l5ZYAZJw": "Papaplatte",
    "UC6y2ZFjZqFsH2y2B01DL2Jw": "GamerBrother",
    "UCL1BdKNz-SJP2PTWZwpUCrA": "Markey",
    "UCqwoHjwau6Js8wOq6LSmCxQ": "Sarazar",
    "UCwl446ypHa5u3YMRqHE81Ng": "SparkofPhoenix",
}

GTA6 = re.compile(r"\bgta\s*-?\s*(?:6|vi)\b|grand\s*theft\s*auto\s*(?:6|vi)\b", re.IGNORECASE)
MAX_PRO_TAG = 4                              # der T470s schneidet nicht beliebig viel
MAX_WARTEND = 2                              # nach einer YouTube-Sperre nicht alles auf einmal laden
MIN_ALTER_H = 3                              # Premieren und laufende Streams erst fertig werden lassen
MAX_ALTER_H = 48                             # Aelteres ist nicht mehr aktuell

STAND = BASIS / "data" / "feed.json"
CRON = ("7,37 * * * * cd $HOME/gaming && .venv/bin/python feed.py "
        ">> $HOME/gaming/data/feed.log 2>&1")
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
      "m": "http://search.yahoo.com/mrss/"}


def feed(kanal_id: str) -> list[dict]:
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={kanal_id}"
    with urllib.request.urlopen(url, timeout=20) as r:
        wurzel = ET.fromstring(r.read())
    raus = []
    for e in wurzel.findall("a:entry", NS):
        link = e.find("a:link", NS)
        zahl = e.find("m:group/m:community/m:statistics", NS)
        if zahl is not None and zahl.get("views") == "0":
            continue                         # angekuendigte Premiere, noch nicht abspielbar
        raus.append({
            "id": e.findtext("yt:videoId", "", NS),
            "titel": e.findtext("a:title", "", NS),
            "kanal": KANAELE[kanal_id],
            "short": "/shorts/" in (link.get("href", "") if link is not None else ""),
            "zeit": datetime.fromisoformat(e.findtext("a:published", "", NS)).timestamp(),
        })
    return raus


def alle_gta_videos() -> tuple[list[dict], int]:
    """Lange GTA-6-Videos aller Kanaele, neueste zuerst, und die Zahl gelesener Feeds."""
    funde, gelesen = [], 0
    for kid, name in KANAELE.items():
        try:
            videos = feed(kid)
        except Exception as e:  # noqa: BLE001 - ein Kanal darf den Rest nicht kosten
            print(f"Feed {name}: {str(e)[:100]}")
            continue
        gelesen += 1
        funde += [v for v in videos if v["id"] and not v["short"] and GTA6.search(v["titel"])]
    return sorted(funde, key=lambda v: -v["zeit"]), gelesen


def einrichten() -> int:
    alt = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
    if alt.returncode != 0 and "no crontab" not in alt.stderr.lower():
        print("Crontab nicht lesbar, nichts geaendert:", alt.stderr.strip())
        return 1
    if "feed.py" in alt.stdout:
        print("Ist schon eingerichtet.")
        return 0
    neu = alt.stdout.rstrip("\n")
    neu = (neu + "\n" if neu else "") + CRON + "\n"
    subprocess.run(["crontab", "-"], input=neu, text=True, check=True)
    print("Eingerichtet: Suche laeuft jetzt alle 30 Minuten.")
    return 0


def main() -> int:
    if "--einrichten" in sys.argv:
        return einrichten()
    probe = "--probe" in sys.argv
    videos, gelesen = alle_gta_videos()
    print(f"{datetime.now(BERLIN):%Y-%m-%d %H:%M} {gelesen}/{len(KANAELE)} Kanaele, {len(videos)} GTA-6-Videos")
    if probe:
        for v in videos[:15]:
            print(f"  {datetime.fromtimestamp(v['zeit'], BERLIN):%d.%m. %H:%M} {v['kanal']}: {v['titel'][:60]}")
        print("YouTube-Sperre aktiv:", "ja" if youtube_gesperrt() else "nein")
        return 0

    try:
        stand = json.loads(STAND.read_text(encoding="utf-8"))
    except FileNotFoundError:
        stand = {}
    if "gesehen" not in stand:
        if gelesen < len(KANAELE) / 2:       # sonst gaelte spaeter Altes als neu
            print("Zu wenige Feeds lesbar, erster Lauf wird wiederholt")
            return 1
        stand = {"gesehen": [v["id"] for v in videos], "tag": "", "heute": 0}
        print("Erster Lauf: Vorhandenes gemerkt, ab jetzt zaehlen neue Videos")
    heute = f"{datetime.now(BERLIN):%Y-%m-%d}"
    if stand["tag"] != heute:
        stand["tag"], stand["heute"] = heute, 0

    bekannt = set(stand["gesehen"]) | {j["video_id"] for j in jobs()}
    wartend = sum(j.get("status") in ("download", "laedt", "geladen", "schneidet") for j in jobs())
    for v in videos:
        alter_h = (time.time() - v["zeit"]) / 3600
        if v["id"] in bekannt or not MIN_ALTER_H <= alter_h <= MAX_ALTER_H:
            continue
        if youtube_gesperrt() or stand["heute"] >= MAX_PRO_TAG or wartend >= MAX_WARTEND:
            break                            # bleibt ungesehen und kommt spaeter dran
        job = neuer_job(f"https://www.youtube.com/watch?v={v['id']}", v["id"])
        job["titel"] = v["titel"]
        job_speichern(job)
        stand["gesehen"].append(v["id"])
        stand["heute"] += 1
        wartend += 1
        print("Auftrag:", v["kanal"], v["titel"])
        melden(f"🎮 Neues Video von {v['kanal']}: {v['titel']}\nIch schneide Clips daraus.")
    stand["gesehen"] = stand["gesehen"][-2000:]
    STAND.parent.mkdir(parents=True, exist_ok=True)
    tmp = STAND.with_suffix(".tmp")
    tmp.write_text(json.dumps(stand), encoding="utf-8")
    tmp.replace(STAND)
    return 0


if __name__ == "__main__":
    sys.exit(main())
