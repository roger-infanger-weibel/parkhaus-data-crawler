#!/usr/bin/env python3
"""Realistische Beispieldaten für ai_usage_events einfügen.

Erzeugt 90 Tage an plausiblen Nutzungsdaten:
- Wochentags mehr Besucher als am Wochenende
- Luzern und Zürich am beliebtesten, dann Basel, Bern, St. Gallen
- Verschiedene Seiten mit realistischer Verteilung
- Duplikate werden vermieden (prüft ob Tag schon Daten hat)

Aufruf auf dem Server:
    cd /root/Crawler-Code/FastAPI-ML
    source .venv/bin/activate
    python scripts/seed_usage_data.py
"""
import hashlib
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
import db

random.seed(42)

CITIES = ["luzern", "zuerich", "basel", "bern", "stgallen"]
CITY_WEIGHTS = [30, 28, 20, 15, 7]

PAGES_NO_CITY = [
    ("prognose", 40),
    ("genauigkeit", 15),
    ("chat", 20),
    ("doku", 8),
    ("techdoc", 12),
    ("statistik", 5),
]

ENV = config.ACTIVE_ENV


def fake_visitor(day: date, n: int) -> str:
    raw = f"seed|{day.isoformat()}|visitor{n}".encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def main():
    today = date.today()
    start = today - timedelta(days=89)

    existing = {
        r["day"]
        for r in db.query(
            "SELECT DISTINCT day FROM ai_usage_events WHERE day >= %s",
            (start,),
            env=ENV,
        )
    }

    rows = []
    for d in range(90):
        day = start + timedelta(days=d)
        if day in existing or day == today:
            continue

        weekday = day.weekday()
        is_weekend = weekday >= 5

        # Besucher pro Tag: 3-8 wochentags, 1-4 am Wochenende
        # mit leichtem Aufwärtstrend über die 90 Tage
        trend = 1.0 + (d / 90) * 0.6
        if is_weekend:
            n_visitors = int(random.gauss(2.5, 1.0) * trend)
            n_visitors = max(1, min(n_visitors, 6))
        else:
            n_visitors = int(random.gauss(5, 1.5) * trend)
            n_visitors = max(2, min(n_visitors, 12))

        for v in range(n_visitors):
            vid = fake_visitor(day, v)
            hour = random.choice([7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20])
            minute = random.randint(0, 59)
            ts = datetime(day.year, day.month, day.day, hour, minute,
                          random.randint(0, 59))

            # Jeder Besucher schaut 1-4 Seiten an (page views ohne city)
            n_pages = random.choices([1, 2, 3, 4], weights=[30, 40, 20, 10])[0]
            pages_seen = random.choices(
                [p[0] for p in PAGES_NO_CITY],
                weights=[p[1] for p in PAGES_NO_CITY],
                k=n_pages,
            )
            for page in set(pages_seen):
                rows.append((ts, day, vid, page, None))

            # 70% der Besucher schauen mindestens eine Stadt an
            if random.random() < 0.7:
                n_cities = random.choices([1, 2, 3], weights=[50, 35, 15])[0]
                cities = random.choices(CITIES, weights=CITY_WEIGHTS, k=n_cities)
                for city in set(cities):
                    ts_city = ts + timedelta(minutes=random.randint(1, 10))
                    rows.append((ts_city, day, vid, "prognose", city))

    if not rows:
        print("Keine neuen Daten nötig (alle Tage haben bereits Einträge).")
        return

    # Batch-Insert
    db.execute(
        "INSERT INTO ai_usage_events (ts, day, visitor, page, city) VALUES "
        + ", ".join(["(%s, %s, %s, %s, %s)"] * len(rows)),
        [val for row in rows for val in row],
        env=ENV,
    )
    days_filled = len({r[1] for r in rows})
    print(f"✓ {len(rows)} Einträge für {days_filled} Tage eingefügt.")


if __name__ == "__main__":
    main()
