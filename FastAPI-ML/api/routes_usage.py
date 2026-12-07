"""Anonyme Nutzungsstatistik: wie viele Besucher, welche Seiten, welche Staedte.

Datenschutz (Prinzip wie Plausible/Umami):
- Keine Cookies, keine IP-Adressen in der Datenbank.
- Besucher-ID = Hash aus IP, Browser-Kennung, Tag und Geheimwert. Sie wechselt
  jeden Tag; ein Besucher ist so pro Tag genau einmal gezaehlt, laesst sich
  aber nicht ueber Tage verfolgen und nicht auf eine IP zurueckrechnen.
- Gezaehlt wird nur, was das Frontend per JavaScript meldet: Bots, die kein
  JavaScript ausfuehren, fallen dadurch weitgehend weg.
"""
import hashlib
import logging
import os
import re
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

import config
import db
from api import get_env
from core.timeutil import now_local

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["usage"])

# Pfad -> kurzer Seitenname. Unbekannte Pfade werden nicht gezaehlt.
PAGES = {
    "/": "prognose",
    "/index.html": "prognose",
    "/accuracy.html": "genauigkeit",
    "/chat.html": "chat",
    "/doku.html": "doku",
    "/techdoc.html": "techdoc",
    "/statistik.html": "statistik",
}

_CITY_RE = re.compile(r"^[a-z]{2,30}$")
_BOT_RE = re.compile(
    r"bot|crawl|spider|slurp|curl|wget|python|httpclient|headless|monitor|scan|preview",
    re.IGNORECASE,
)

# Eigener Geheimwert fuer die Besucher-ID; ohne ihn wird ein aus dem
# DB-Passwort abgeleiteter Wert genommen, damit es auch ohne .env-Eintrag geht.
_SECRET = os.environ.get("AI_USAGE_SECRET") or ("usage|" + config.DB_PASSWORD)

_tables_ok: set[str] = set()


def _ensure_table(env: str) -> None:
    if env in _tables_ok:
        return
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_usage_events (
            id       BIGINT AUTO_INCREMENT PRIMARY KEY,
            ts       DATETIME NOT NULL,
            day      DATE NOT NULL,
            visitor  CHAR(16) NOT NULL,
            page     VARCHAR(32) NOT NULL,
            city     VARCHAR(32) NULL,
            KEY idx_usage_day (day),
            KEY idx_usage_day_city (day, city)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """,
        env=env,
    )
    _tables_ok.add(env)


def client_ip(request: Request) -> str:
    """Echte Client-IP hinter Nginx (X-Real-IP / X-Forwarded-For)."""
    real = request.headers.get("x-real-ip")
    if real:
        return real.strip()
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else ""


def visitor_id(ip: str, user_agent: str, day: date, secret: str = _SECRET) -> str:
    raw = f"{secret}|{day.isoformat()}|{ip}|{user_agent}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def is_bot(user_agent: str) -> bool:
    return not user_agent or bool(_BOT_RE.search(user_agent))


def normalize_page(path: str) -> Optional[str]:
    return PAGES.get((path or "").split("?")[0].split("#")[0])


def normalize_city(city: Optional[str]) -> Optional[str]:
    if not city:
        return None
    city = city.strip().lower()
    return city if _CITY_RE.match(city) else None


class TrackRequest(BaseModel):
    page: str = Field(min_length=1, max_length=200)
    city: Optional[str] = Field(default=None, max_length=40)


@router.post("/track", status_code=204)
def track(req: TrackRequest, request: Request, env: str = Depends(get_env)):
    """Seitenaufruf bzw. angezeigte Stadt melden. Antwortet immer leer (204)."""
    ua = request.headers.get("user-agent", "")
    page = normalize_page(req.page)
    if page is None or is_bot(ua):
        return None
    now = now_local()
    try:
        _ensure_table(env)
        db.execute(
            "INSERT INTO ai_usage_events (ts, day, visitor, page, city) "
            "VALUES (%s, %s, %s, %s, %s)",
            (now, now.date(), visitor_id(client_ip(request), ua, now.date()),
             page, normalize_city(req.city)),
            env=env,
        )
    except Exception:
        logger.warning("Nutzungs-Ereignis konnte nicht gespeichert werden", exc_info=True)
    return None


@router.get("/usage/summary")
def usage_summary(days: int = Query(default=90, ge=1, le=3650),
                  env: str = Depends(get_env)):
    """Besucher pro Tag, pro Stadt und Tag, und pro Seite."""
    _ensure_table(env)
    since = now_local().date() - timedelta(days=days - 1)
    per_day = db.query(
        """
        SELECT day, COUNT(DISTINCT visitor) AS users, SUM(city IS NULL) AS views
        FROM ai_usage_events WHERE day >= %s
        GROUP BY day ORDER BY day
        """,
        (since,), env=env,
    )
    per_city = db.query(
        """
        SELECT day, city, COUNT(DISTINCT visitor) AS users
        FROM ai_usage_events WHERE day >= %s AND city IS NOT NULL
        GROUP BY day, city ORDER BY day, city
        """,
        (since,), env=env,
    )
    per_page = db.query(
        """
        SELECT page, COUNT(DISTINCT day, visitor) AS users, COUNT(*) AS views
        FROM ai_usage_events WHERE day >= %s AND city IS NULL
        GROUP BY page ORDER BY users DESC
        """,
        (since,), env=env,
    )
    return {
        "since": since.isoformat(),
        "days": [{"day": r["day"].isoformat(), "users": int(r["users"]),
                  "views": int(r["views"] or 0)} for r in per_day],
        "cities": [{"day": r["day"].isoformat(), "city": r["city"],
                    "users": int(r["users"])} for r in per_city],
        "pages": [{"page": r["page"], "users": int(r["users"]),
                   "views": int(r["views"])} for r in per_page],
    }
