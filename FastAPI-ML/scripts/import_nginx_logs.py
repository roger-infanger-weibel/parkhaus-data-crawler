"""Alte Nginx-Logs einmalig in die Nutzungsstatistik (ai_usage_events) uebernehmen.

    python -m scripts.import_nginx_logs --dry-run      # nur anzeigen
    python -m scripts.import_nginx_logs                # in prod schreiben

Damit die alten Zahlen zu den neuen passen, zaehlt der Import nach denselben
Regeln wie /api/track:
- Nur IPs, deren Browser JavaScript ausgefuehrt hat. Erkennbar an API-Aufrufen
  mit ?env=..., die nur das Frontend so macht (z.B. /api/version auf jeder
  Seite). Bots, die nur HTML holen, fallen damit weg.
- Besucher-ID = derselbe Tages-Hash wie im Live-Betrieb; die IP wird nicht
  gespeichert.
- Seitenaufrufe aus den HTML-Anfragen, Staedte aus /api/forecast/.../<stadt>
  (pro Besucher, Tag und Stadt einmal, wie im Live-Betrieb pro Seitenaufruf).

Nicht moeglich aus den Logs: eigene Besuche im Admin-Modus herausfiltern.

Uebersprungen werden heute und alle Tage, fuer die schon Daten in der Tabelle
stehen. Der Import kann darum gefahrlos mehrmals laufen.
"""
import argparse
import glob
import gzip
import re
from collections import Counter
from datetime import date, datetime
from typing import Iterable, Iterator, Optional

import db
from api import routes_usage as U
from core.timeutil import now_local

LOG_GLOB = "/var/log/nginx/access.log*"

_LINE_RE = re.compile(
    r'^(?P<ip>\S+) \S+ \S+ \[(?P<ts>[^\]]+)\] "(?P<method>[A-Z]+) (?P<path>\S+)[^"]*" '
    r'(?P<status>\d{3}) \S+ "[^"]*" "(?P<ua>[^"]*)"'
)
_CITY_PATH_RE = re.compile(r"^/api/forecast/(?:current|parkhaus|best)/([^/?]+)")


def parse_line(line: str) -> Optional[dict]:
    m = _LINE_RE.match(line)
    if not m:
        return None
    try:
        ts = datetime.strptime(m["ts"], "%d/%b/%Y:%H:%M:%S %z").replace(tzinfo=None)
    except ValueError:
        return None
    return {"ip": m["ip"], "ts": ts, "method": m["method"], "path": m["path"],
            "status": int(m["status"]), "ua": m["ua"]}


def read_lines(pattern: str = LOG_GLOB) -> Iterator[str]:
    for path in sorted(glob.glob(pattern)):
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
            yield from fh


def build_events(lines: Iterable[str], skip_days: set[date]) -> list[tuple]:
    """Zeilen -> Ereignisse (ts, day, visitor, page, city) nach Live-Regeln."""
    hits = []
    js_clients: set[tuple] = set()   # (day, ip, ua) mit Frontend-API-Aufruf
    for line in lines:
        h = parse_line(line)
        if not h or h["status"] >= 400 or U.is_bot(h["ua"]):
            continue
        day = h["ts"].date()
        if day in skip_days:
            continue
        if h["path"].startswith("/api/") and "env=" in h["path"]:
            js_clients.add((day, h["ip"], h["ua"]))
        hits.append((h, day))

    events, seen_city = [], set()
    for h, day in hits:
        key = (day, h["ip"], h["ua"])
        if key not in js_clients:
            continue
        visitor = U.visitor_id(h["ip"], h["ua"], day)
        page = U.normalize_page(h["path"]) if h["method"] == "GET" else None
        if page:
            events.append((h["ts"], day, visitor, page, None))
            continue
        m = _CITY_PATH_RE.match(h["path"])
        city = U.normalize_city(m.group(1)) if m else None
        if city and (day, visitor, city) not in seen_city:
            seen_city.add((day, visitor, city))
            events.append((h["ts"], day, visitor, "prognose", city))
    return events


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env", default="prod", choices=["prod", "test"])
    ap.add_argument("--logs", default=LOG_GLOB, help="Pfadmuster der Logdateien")
    ap.add_argument("--dry-run", action="store_true", help="nur zaehlen, nichts schreiben")
    args = ap.parse_args()

    U._ensure_table(args.env)
    existing = {r["day"] for r in db.query(
        "SELECT DISTINCT day FROM ai_usage_events", env=args.env)}
    today = now_local().date()
    skip = existing | {today}

    events = build_events(read_lines(args.logs), skip_days=skip)
    events = [e for e in events if e[1] < today]

    per_day = {}
    for ts, day, visitor, page, city in events:
        d = per_day.setdefault(day, {"users": set(), "cities": Counter()})
        d["users"].add(visitor)
        if city:
            d["cities"][city] += 1
    for day in sorted(per_day):
        d = per_day[day]
        staedte = ", ".join(f"{c} {n}" for c, n in sorted(d["cities"].items())) or "-"
        print(f"{day}  {len(d['users']):4d} Besucher   Staedte: {staedte}")
    if existing:
        print(f"Uebersprungen (schon Daten vorhanden): {len(existing)} Tage")
    print(f"{len(events)} Ereignisse an {len(per_day)} Tagen")

    if args.dry_run or not events:
        print("Nichts geschrieben." if args.dry_run else "Nichts zu importieren.")
        return
    n = db.executemany(
        "INSERT INTO ai_usage_events (ts, day, visitor, page, city) "
        "VALUES (%s, %s, %s, %s, %s)", events, env=args.env)
    print(f"{n} Ereignisse in {args.env} gespeichert.")


if __name__ == "__main__":
    main()
