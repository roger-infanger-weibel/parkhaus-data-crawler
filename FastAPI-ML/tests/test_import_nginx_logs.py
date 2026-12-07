"""Import alter Nginx-Logs: gleiche Zaehlregeln wie /api/track."""
from datetime import date

from scripts import import_nginx_logs as I

B = "Mozilla/5.0 (Windows NT 10.0) Chrome/131.0"
LOG = [
    # echter Browser: HTML + API mit ?env= -> zaehlt, Stadt Luzern einmal trotz Polling
    f'1.1.1.1 - - [05/Dec/2026:10:00:00 +0100] "GET / HTTP/1.1" 200 10 "-" "{B}"',
    f'1.1.1.1 - - [05/Dec/2026:10:00:01 +0100] "GET /api/version?env=prod HTTP/1.1" 200 10 "-" "{B}"',
    f'1.1.1.1 - - [05/Dec/2026:10:00:02 +0100] "GET /api/forecast/current/luzern?env=prod HTTP/1.1" 200 10 "-" "{B}"',
    f'1.1.1.1 - - [05/Dec/2026:10:05:02 +0100] "GET /api/forecast/current/luzern?env=prod HTTP/1.1" 200 10 "-" "{B}"',
    f'1.1.1.1 - - [05/Dec/2026:10:06:00 +0100] "GET /chat.html HTTP/1.1" 304 0 "-" "{B}"',
    # holt nur HTML, kein JavaScript -> zaehlt nicht
    f'2.2.2.2 - - [05/Dec/2026:11:00:00 +0100] "GET / HTTP/1.1" 200 10 "-" "{B}"',
    # Bot -> zaehlt nicht
    '3.3.3.3 - - [05/Dec/2026:11:00:00 +0100] "GET /api/version?env=prod HTTP/1.1" 200 10 "-" "Googlebot/2.1"',
    # Tag mit vorhandenen Daten -> uebersprungen
    f'4.4.4.4 - - [06/Dec/2026:09:00:00 +0100] "GET /?x HTTP/1.1" 200 10 "-" "{B}"',
    f'4.4.4.4 - - [06/Dec/2026:09:00:01 +0100] "GET /api/version?env=prod HTTP/1.1" 200 10 "-" "{B}"',
    "kaputte zeile",
]


def test_build_events_follows_live_rules():
    ev = I.build_events(LOG, skip_days={date(2026, 12, 6)})
    pages = sorted(((e[3], e[4]) for e in ev), key=lambda p: (p[0], p[1] or ""))
    assert pages == [("chat", None), ("prognose", None), ("prognose", "luzern")]
    assert {e[2] for e in ev} == {I.U.visitor_id("1.1.1.1", B, date(2026, 12, 5))}
    assert all("1.1.1.1" not in str(e) for e in ev)
