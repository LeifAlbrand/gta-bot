#!/usr/bin/env python3
"""
GTA-YouTube-Weiterleitung fuer Telegram.

Liest die Kanaele aus channels.txt, holt die RSS-Feeds von YouTube,
filtert Videos mit GTA im Titel und schickt neue Treffer an Telegram.
Bereits gesendete Videos werden in state.json gemerkt.

Benoetigt nur die Python-Standardbibliothek.
Umgebungsvariablen: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
"""

import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

BASE = Path(__file__).resolve().parent
CHANNELS_FILE = BASE / "channels.txt"
STATE_FILE = BASE / "state.json"

# Was als GTA-Video zaehlt (Gross-/Kleinschreibung egal).
# Trifft z. B. "GTA 6", "GTA VI", "gta6", "GTA Online", "Grand Theft Auto".
GTA_PATTERN = re.compile(r"\bgta|grand\s*theft\s*auto", re.IGNORECASE)

# True = auch die Videobeschreibung durchsuchen (mehr Treffer, mehr Fehlalarme)
SEARCH_DESCRIPTION = False

# True = Shorts ignorieren
SKIP_SHORTS = False

MAX_SEEN_PER_CHANNEL = 200
UA = "Mozilla/5.0 (X11; Linux x86_64) gta-telegram-bot/1.0"

NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


def http_get(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept-Language": "de-DE,de;q=0.9",
            # Umgeht die EU-Cookie-Zustimmungsseite von YouTube
            "Cookie": "CONSENT=YES+cb; SOCS=CAI",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", errors="replace")


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"resolved": {}, "seen": {}}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def read_channels() -> list[str]:
    lines = CHANNELS_FILE.read_text(encoding="utf-8").splitlines()
    out = []
    for l in lines:
        l = l.split("#", 1)[0].strip()  # Kommentare entfernen
        if l:
            out.append(l)
    return out


def resolve_channel_id(entry: str, cache: dict) -> str | None:
    """Akzeptiert UC...-ID, @handle oder eine Kanal-URL."""
    if entry in cache:
        return cache[entry]

    m = re.search(r"(UC[\w-]{22})", entry)
    if m:
        cache[entry] = m.group(1)
        return m.group(1)

    if entry.startswith("http"):
        url = entry
    else:
        handle = entry if entry.startswith("@") else "@" + entry
        url = "https://www.youtube.com/" + urllib.parse.quote(handle)

    try:
        page = http_get(url)
    except Exception as e:
        print(f"[WARN] Kanal nicht abrufbar: {entry} ({e})")
        return None

    for pat in (
        r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"',
        r'"externalId":"(UC[\w-]{22})"',
        r'"channelId":"(UC[\w-]{22})"',
    ):
        m = re.search(pat, page)
        if m:
            cache[entry] = m.group(1)
            print(f"[INFO] {entry} -> {m.group(1)}")
            return m.group(1)

    print(f"[WARN] Keine Kanal-ID gefunden fuer: {entry}")
    return None


def fetch_feed(channel_id: str) -> tuple[str, list[dict]]:
    xml = http_get(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}")
    return parse_feed(xml)


def parse_feed(xml: str) -> tuple[str, list[dict]]:
    root = ET.fromstring(xml)
    channel_name = root.findtext("atom:title", default="", namespaces=NS)
    videos = []
    for e in root.findall("atom:entry", NS):
        link_el = e.find("atom:link", NS)
        videos.append(
            {
                "id": e.findtext("yt:videoId", default="", namespaces=NS),
                "title": e.findtext("atom:title", default="", namespaces=NS),
                "url": link_el.get("href") if link_el is not None else "",
                "published": e.findtext("atom:published", default="", namespaces=NS),
                "description": e.findtext(
                    "media:group/media:description", default="", namespaces=NS
                ),
            }
        )
    return channel_name, videos


def is_gta(video: dict) -> bool:
    text = video["title"]
    if SEARCH_DESCRIPTION:
        text += " " + video["description"]
    return bool(GTA_PATTERN.search(text))


def is_short(video: dict) -> bool:
    if "/shorts/" in video["url"]:
        return True
    # Shorts-URL liefert 200, normale Videos werden umgeleitet
    req = urllib.request.Request(
        f"https://www.youtube.com/shorts/{video['id']}",
        method="HEAD",
        headers={"User-Agent": UA},
    )

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    try:
        opener = urllib.request.build_opener(NoRedirect)
        return opener.open(req, timeout=10).status == 200
    except Exception:
        return False


def send_telegram(token: str, chat_id: str, channel: str, video: dict) -> None:
    text = (
        f"<b>{html.escape(channel)}</b>\n"
        f"{html.escape(video['title'])}\n"
        f"{video['url']}"
    )
    data = urllib.parse.urlencode(
        {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    ).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage", data=data
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        if r.status != 200:
            raise RuntimeError(f"Telegram-Fehler {r.status}")


def main() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    dry_run = "--dry-run" in sys.argv
    if not dry_run and (not token or not chat_id):
        print("TELEGRAM_BOT_TOKEN und TELEGRAM_CHAT_ID muessen gesetzt sein.")
        return 1

    state = load_state()
    state.setdefault("resolved", {})
    state.setdefault("seen", {})

    sent = 0
    for entry in read_channels():
        cid = resolve_channel_id(entry, state["resolved"])
        if not cid:
            continue
        try:
            name, videos = fetch_feed(cid)
        except Exception as e:
            print(f"[WARN] Feed-Fehler bei {entry}: {e}")
            continue

        first_run = cid not in state["seen"]
        seen = state["seen"].setdefault(cid, [])

        # Aelteste zuerst senden, damit die Reihenfolge im Chat stimmt
        for v in sorted(videos, key=lambda x: x["published"]):
            if not v["id"] or v["id"] in seen:
                continue
            seen.append(v["id"])
            # Beim ersten Lauf nur merken, nicht alte Videos fluten
            if first_run or not is_gta(v):
                continue
            if SKIP_SHORTS and is_short(v):
                continue
            print(f"[NEU] {name}: {v['title']}")
            if not dry_run:
                send_telegram(token, chat_id, name, v)
            sent += 1

        state["seen"][cid] = seen[-MAX_SEEN_PER_CHANNEL:]
        if first_run:
            print(f"[INFO] {name}: erster Lauf, {len(videos)} Videos als bekannt markiert")

    if not dry_run:
        save_state(state)
    print(f"Fertig. {sent} neue GTA-Videos gesendet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
