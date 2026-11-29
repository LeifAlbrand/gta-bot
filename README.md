# GTA-YouTube → Telegram

Prüft alle 30 Minuten die Kanäle aus `channels.txt` und schickt neue Videos mit "GTA" im Titel an deinen Telegram-Bot.

## Einrichtung

1. **Chat-ID holen:** Schreib deinem Bot in Telegram `/start`. Dann im Browser öffnen:
   `https://api.telegram.org/bot<DEIN_TOKEN>/getUpdates`
   Die Zahl bei `"chat":{"id": ...}` ist deine Chat-ID.
2. **Kanäle eintragen** in `channels.txt` (ein @handle pro Zeile).
3. **GitHub-Repo anlegen** (öffentlich ist am einfachsten, siehe unten) und alle Dateien hochladen, inklusive des Ordners `.github`.
4. **Secrets setzen:** Repo → Settings → Secrets and variables → Actions → New repository secret
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
5. **Erster Lauf:** Actions → "GTA YouTube Bot" → Run workflow.
   Der erste Lauf merkt sich nur die vorhandenen Videos und schickt nichts. Ab dann kommt jedes neue GTA-Video.

## Öffentlich oder privat?

Bei öffentlichen Repos sind GitHub Actions kostenlos. Bei privaten Repos gibt es 2.000 Freiminuten im Monat, und jeder Lauf zählt als mindestens 1 Minute. Alle 30 Minuten sind etwa 1.440 Minuten im Monat, das passt. Alle 15 Minuten würden das Limit überschreiten. Der Token liegt in beiden Fällen geschützt in den Secrets.

## Anpassen (oben in bot.py)

- `GTA_PATTERN`: welche Begriffe zählen
- `SEARCH_DESCRIPTION = True`: auch die Beschreibung durchsuchen
- `SKIP_SHORTS = True`: Shorts ignorieren

## Lokal testen

```
python bot.py --dry-run
```
Zeigt Treffer an, ohne etwas zu senden oder den Status zu speichern.
