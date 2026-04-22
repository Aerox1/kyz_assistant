"""Astrology helpers: sun sign from birth date, daily horoscope fetch,
lightweight geocoding of a birth city.

External services used (all free, no key required):
- horoscope-app-api.vercel.app — daily horoscope text per sun sign.
- nominatim.openstreetmap.org — reverse/forward geocoding for birth city.

Both are best-effort: if the service is slow or unreachable we degrade to
returning structured "unavailable" rather than blocking the user.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

import httpx

log = logging.getLogger(__name__)

# The original vercel-hosted mirror returns 308 → freehoroscopeapi.com. Point
# directly at the canonical origin so we don't depend on httpx.follow_redirects
# and avoid the round-trip latency.
_HOROSCOPE_BASE = "https://freehoroscopeapi.com/api/v1"
_NOMINATIM = "https://nominatim.openstreetmap.org/search"
_USER_AGENT = "kyz-assistant/1.0 (personal Telegram bot)"

# (sign, start_month, start_day, end_month, end_day, element, ruling_planet)
# Ranges wrap calendar year only for Capricorn (Dec 22 .. Jan 19). We handle
# that by checking the (month, day) tuple against both halves of its range.
SIGN_DATA: list[dict[str, Any]] = [
    {"sign": "capricorn",   "start": (12, 22), "end": (1, 19),  "element": "earth", "planet": "Saturn"},
    {"sign": "aquarius",    "start": (1, 20),  "end": (2, 18),  "element": "air",   "planet": "Uranus"},
    {"sign": "pisces",      "start": (2, 19),  "end": (3, 20),  "element": "water", "planet": "Neptune"},
    {"sign": "aries",       "start": (3, 21),  "end": (4, 19),  "element": "fire",  "planet": "Mars"},
    {"sign": "taurus",      "start": (4, 20),  "end": (5, 20),  "element": "earth", "planet": "Venus"},
    {"sign": "gemini",      "start": (5, 21),  "end": (6, 20),  "element": "air",   "planet": "Mercury"},
    {"sign": "cancer",      "start": (6, 21),  "end": (7, 22),  "element": "water", "planet": "Moon"},
    {"sign": "leo",         "start": (7, 23),  "end": (8, 22),  "element": "fire",  "planet": "Sun"},
    {"sign": "virgo",       "start": (8, 23),  "end": (9, 22),  "element": "earth", "planet": "Mercury"},
    {"sign": "libra",       "start": (9, 23),  "end": (10, 22), "element": "air",   "planet": "Venus"},
    {"sign": "scorpio",     "start": (10, 23), "end": (11, 21), "element": "water", "planet": "Pluto"},
    {"sign": "sagittarius", "start": (11, 22), "end": (12, 21), "element": "fire",  "planet": "Jupiter"},
]

SIGN_EMOJI = {
    "aries": "♈", "taurus": "♉", "gemini": "♊", "cancer": "♋",
    "leo": "♌", "virgo": "♍", "libra": "♎", "scorpio": "♏",
    "sagittarius": "♐", "capricorn": "♑", "aquarius": "♒", "pisces": "♓",
}


def sun_sign_for(d: date) -> str:
    """Return sun sign slug for a given date. Date-only (ignores year)."""
    m, day = d.month, d.day
    # Handle capricorn wrap (Dec 22 .. Jan 19)
    if (m == 12 and day >= 22) or (m == 1 and day <= 19):
        return "capricorn"
    for sd in SIGN_DATA:
        if sd["sign"] == "capricorn":
            continue
        (sm, sdd) = sd["start"]
        (em, edd) = sd["end"]
        if (m == sm and day >= sdd) or (m == em and day <= edd):
            return sd["sign"]
    return "capricorn"  # unreachable in theory; defensive fallback


def sign_meta(sign: str) -> dict[str, Any]:
    for sd in SIGN_DATA:
        if sd["sign"] == sign:
            return {
                "sign": sd["sign"],
                "element": sd["element"],
                "planet": sd["planet"],
                "emoji": SIGN_EMOJI.get(sd["sign"], ""),
            }
    return {"sign": sign, "element": "", "planet": "", "emoji": ""}


async def fetch_daily_horoscope(sign: str, *, day: str = "TODAY") -> dict[str, Any]:
    """Fetch daily horoscope text for a sun sign. Returns:
    { ok: bool, sign: str, text: str, mood: str | None, date: str | None, source: str, error: str | None }
    Never raises — caller branches on `ok`.
    """
    sign = (sign or "").lower().strip()
    if sign not in SIGN_EMOJI:
        return {"ok": False, "sign": sign, "text": "", "mood": None,
                "date": None, "source": "", "error": f"unknown sign: {sign}"}

    url = f"{_HOROSCOPE_BASE}/get-horoscope/daily"
    try:
        async with httpx.AsyncClient(
            timeout=8.0,
            headers={"User-Agent": _USER_AGENT},
            follow_redirects=True,
        ) as client:
            resp = await client.get(url, params={"sign": sign, "day": day})
            resp.raise_for_status()
            payload = resp.json()
    except Exception as e:
        log.warning("horoscope fetch failed for %s: %s", sign, e)
        return {"ok": False, "sign": sign, "text": "", "mood": None,
                "date": None, "source": "horoscope-app-api",
                "error": f"{type(e).__name__}: {e}"}

    # API shape: {"data": {"date": "...", "period": "daily", "sign": "...",
    #   "horoscope": "..."}}. The original mirror used key `horoscope_data`;
    # accept both so we survive upstream renames.
    data = payload.get("data") or {}
    text = (data.get("horoscope") or data.get("horoscope_data") or "").strip()
    date_s = data.get("date")
    if not text:
        return {"ok": False, "sign": sign, "text": "", "mood": None,
                "date": date_s, "source": "horoscope-app-api",
                "error": "empty horoscope response"}
    return {
        "ok": True,
        "sign": sign,
        "text": text,
        "mood": None,  # this API doesn't report mood
        "date": date_s,
        "source": "horoscope-app-api",
        "error": None,
    }


async def geocode_city(query: str) -> dict[str, Any]:
    """Nominatim forward geocode. Returns:
    { ok, display_name, latitude, longitude, error }
    Best-effort: returns ok=False on any failure so callers can proceed.
    """
    query = (query or "").strip()
    if not query:
        return {"ok": False, "error": "empty query"}
    try:
        async with httpx.AsyncClient(timeout=8.0, headers={"User-Agent": _USER_AGENT}) as client:
            resp = await client.get(_NOMINATIM, params={
                "q": query,
                "format": "json",
                "limit": 1,
            })
            resp.raise_for_status()
            rows = resp.json()
    except Exception as e:
        log.warning("geocode failed for %s: %s", query, e)
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    if not rows:
        return {"ok": False, "error": "no match"}
    row = rows[0]
    try:
        lat = float(row["lat"])
        lon = float(row["lon"])
    except Exception:
        return {"ok": False, "error": "bad coords from geocoder"}
    return {
        "ok": True,
        "display_name": row.get("display_name") or query,
        "latitude": lat,
        "longitude": lon,
        "error": None,
    }
