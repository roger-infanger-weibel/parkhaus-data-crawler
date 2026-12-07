"""Anonyme Nutzungsstatistik: Besucher-ID, Filter und /api/track."""
from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import routes_usage as U

BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"


def test_visitor_id_stable_within_day_and_changes_next_day():
    a = U.visitor_id("1.2.3.4", BROWSER, date(2026, 12, 7), secret="s")
    assert a == U.visitor_id("1.2.3.4", BROWSER, date(2026, 12, 7), secret="s")
    assert a != U.visitor_id("1.2.3.4", BROWSER, date(2026, 12, 8), secret="s")
    assert a != U.visitor_id("1.2.3.5", BROWSER, date(2026, 12, 7), secret="s")
    assert len(a) == 16 and "1.2.3.4" not in a


@pytest.mark.parametrize("ua", ["", "Googlebot/2.1", "curl/8.4", "python-requests/2.31",
                                "Mozilla/5.0 (compatible; bingbot/2.0)", "HeadlessChrome/120"])
def test_bots_are_filtered(ua):
    assert U.is_bot(ua)


def test_browser_is_not_bot():
    assert not U.is_bot(BROWSER)


def test_normalize_page_and_city():
    assert U.normalize_page("/") == "prognose"
    assert U.normalize_page("/chat.html?x=1") == "chat"
    assert U.normalize_page("/wp-login.php") is None
    assert U.normalize_city("Luzern") == "luzern"
    assert U.normalize_city("x'; DROP TABLE") is None
    assert U.normalize_city(None) is None


@pytest.fixture
def client(monkeypatch):
    calls = []
    monkeypatch.setattr(U, "_ensure_table", lambda env: None)
    monkeypatch.setattr(U.db, "execute", lambda sql, params=None, env=None: calls.append((params, env)) or 1)
    app = FastAPI()
    app.include_router(U.router)
    return TestClient(app), calls


def test_track_stores_hashed_visitor_not_ip(client):
    c, calls = client
    r = c.post("/api/track?env=prod", json={"page": "/", "city": "luzern"},
               headers={"User-Agent": BROWSER, "X-Real-IP": "203.0.113.9"})
    assert r.status_code == 204
    assert len(calls) == 1
    (ts, day, visitor, page, city), env = calls[0]
    assert (page, city, env) == ("prognose", "luzern", "prod")
    assert "203.0.113.9" not in str(calls[0])
    assert visitor == U.visitor_id("203.0.113.9", BROWSER, day)


def test_track_ignores_bots_and_unknown_pages(client):
    c, calls = client
    c.post("/api/track", json={"page": "/"}, headers={"User-Agent": "Googlebot"})
    c.post("/api/track", json={"page": "/admin.php"}, headers={"User-Agent": BROWSER})
    assert calls == []
