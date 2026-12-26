"""Dutch Islamic holiday dates: RHCN observations + AlAdhan calendar cross-checks.

RHCN is treated as the local observed source when a month announcement exists.
AlAdhan UAQ and DIYANET are independent calculated estimates, not sightings.
No calculated estimate is labelled as an official/confirmed sighting.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import requests
from icalendar import Calendar
from hijridate import Gregorian, Hijri

LOGGER = logging.getLogger(__name__)
_EVENTS_MEMO = {}
CACHE_PATH = Path("data/islamic_dates.json")
ALADHAN_BASE = "https://api.aladhan.com/v1"
RHCN_FEED = "https://www5.roeyatehilaal.nl/v1/calendar.ics?spelling=urdu&lang=nl"
RHCN_ANNOUNCEMENTS = "https://www5.roeyatehilaal.nl/bekendmakingen"
CACHE_MAX_AGE_DAYS = 30
TIMEOUT_SECONDS = 20

MONTH_ALIASES = {
    1: ("muharram", "moharram", "moharram"),
    2: ("safar",),
    3: ("rabi ul awwal", "rabi al-awwal", "rabbi-ul-awwal", "rabiulawwal"),
    4: ("rabi ul aakhir", "rabi al-thani", "rabi us sani", "rabi-us-sani"),
    5: ("jamadi ul awwal", "jumada al-awwal", "jamadi ul awwal"),
    6: ("jamadi ul aakhir", "jumada al-akhirah", "jamada al-akhir"),
    7: ("rajab", "radjal"),
    8: ("shaban", "sha'ban", "shaaban"),
    9: ("ramadan", "ramzan", "ramaḍān"),
    10: ("shawwal", "shawal"),
    11: ("dhul qidah", "dhu al-qidah", "zulqadah", "zilqadah"),
    12: ("dhul hijjah", "dhu al-hijjah", "zulhijjah", "zil-hijjah"),
}


def _load_cache() -> dict:
    if not CACHE_PATH.exists():
        return {"schema_version": 1, "api": {}, "rhcn": {}}
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        if data.get("schema_version") != 1:
            raise ValueError("Unsupported cache schema")
        data.setdefault("api", {})
        data.setdefault("rhcn", {})
        return data
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        LOGGER.warning("Could not read Islamic date cache (%s); rebuilding it", exc)
        return {"schema_version": 1, "api": {}, "rhcn": {}}


def _save_cache(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _parse_aladhan_date(payload: dict) -> Optional[date]:
    if payload.get("code") != 200:
        return None
    raw = payload.get("data", {}).get("gregorian", {}).get("date")
    if not raw:
        return None
    return datetime.strptime(raw, "%d-%m-%Y").date()


def _aladhan_date(hijri_year: int, month: int, day: int, method: str, cache: dict) -> Optional[date]:
    key = f"{hijri_year}-{month:02d}-{day:02d}-{method}"
    cached = cache["api"].get(key)
    today = date.today()
    if cached:
        fetched = date.fromisoformat(cached["fetched_at"])
        # For historical years, the cached result is immutable in practice.
        is_historical = int(cached["date"][:4]) < today.year - 1
        if is_historical or (today - fetched).days < CACHE_MAX_AGE_DAYS:
            return date.fromisoformat(cached["date"])

    hijri_string = f"{day:02d}-{month:02d}-{hijri_year}"
    url = f"{ALADHAN_BASE}/hToG/{hijri_string}"
    try:
        response = requests.get(
            url,
            params={"calendarMethod": method},
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": "DutchHolidayCalendar/1.0"},
        )
        response.raise_for_status()
        result = _parse_aladhan_date(response.json())
        if result:
            cache["api"][key] = {"date": result.isoformat(), "fetched_at": today.isoformat()}
            return result
        LOGGER.warning("AlAdhan returned no date for %s (%s)", hijri_string, method)
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        LOGGER.warning("AlAdhan request failed for %s (%s): %s", hijri_string, method, exc)

    if cached:
        return date.fromisoformat(cached["date"])
    return None


def _normalise_text(value: str) -> str:
    value = value.lower().replace("’", "'").replace("ā", "a").replace("ī", "i").replace("ū", "u")
    return re.sub(r"\s+", " ", value).strip()


def _month_number(text: str) -> Optional[int]:
    normal = _normalise_text(text)
    for number, aliases in MONTH_ALIASES.items():
        for alias in aliases:
            if _normalise_text(alias) in normal:
                return number
    return None


def _parse_rhcn_feed(cache: dict) -> dict:
    """Return {(Hijri year, Hijri month): Gregorian first day} from RHCN iCal."""
    today = date.today()
    old = cache.get("rhcn", {})
    try:
        response = requests.get(
            RHCN_FEED,
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": "DutchHolidayCalendar/1.0", "Accept": "text/calendar"},
        )
        response.raise_for_status()
        cal = Calendar.from_ical(response.content)
        found = {}
        for component in cal.walk("VEVENT"):
            start = component.get("dtstart")
            if not start:
                continue
            start_value = start.dt
            if isinstance(start_value, datetime):
                start_value = start_value.date()
            if not isinstance(start_value, date):
                continue
            text = " ".join(
                str(component.get(field, ""))
                for field in ("summary", "description", "categories", "location")
            )
            month = _month_number(text)
            year_match = re.search(r"(?<!\d)(14\d{2})(?!\d)", text)
            # Some feeds omit the Hijri year in the summary; try UID/description too.
            if month is None or not year_match:
                continue
            hijri_year = int(year_match.group(1))
            # Month-start events are identified by an explicit first-day marker.
            if not re.search(r"(?:^|\D)(?:1|01)(?:\D|$)|eerste dag|begin van", text.lower()):
                continue
            found[(hijri_year, month)] = start_value

        # Preserve last successful feed snapshot only if a fresh feed is empty.
        if found:
            # Merge instead of replacing: some feed versions may expose only a
            # rolling subset of historical month announcements.
            merged = dict(old.get("months", {}))
            merged.update({
                f"{year}-{month:02d}": day.isoformat()
                for (year, month), day in found.items()
            })
            cache["rhcn"] = {
                "fetched_at": today.isoformat(),
                "months": merged,
            }
            return {
                tuple(map(int, key.split("-"))): date.fromisoformat(value)
                for key, value in merged.items()
            }
        LOGGER.warning("RHCN iCal was reachable but no Hijri month-start events could be parsed")
    except (requests.RequestException, ValueError, TypeError) as exc:
        LOGGER.warning("Could not refresh RHCN iCal feed: %s", exc)

    # Keep the last known successful source snapshot if the site is temporarily down.
    return {
        tuple(map(int, key.split("-"))): date.fromisoformat(value)
        for key, value in old.get("months", {}).items()
    }


def _fallback_hijridate(year: int, month: int, day: int) -> Optional[date]:
    try:
        g = Hijri(year, month, day).to_gregorian()
        return date(g.year, g.month, g.day)
    except (ValueError, OverflowError):
        return None


def _choose_date(
    year: int,
    month: int,
    day: int,
    rhcn_months: dict,
    cache: dict,
) -> tuple[Optional[date], str, str]:
    """Return chosen date, status, explanation. RHCN observed start wins locally."""
    rhcn_start = rhcn_months.get((year, month))
    if rhcn_start:
        chosen = rhcn_start + timedelta(days=day - 1)
        ua = _aladhan_date(year, month, day, "UAQ", cache)
        dy = _aladhan_date(year, month, day, "DIYANET", cache)
        estimates = [x for x in (ua, dy) if x]
        spread = ""
        if estimates:
            spread = "; berekende bronnen: " + ", ".join(sorted({x.isoformat() for x in estimates}))
        return chosen, "bevestigd via RHCN (Nederlandse maanwaarneming)", spread

    ua = _aladhan_date(year, month, day, "UAQ", cache)
    dy = _aladhan_date(year, month, day, "DIYANET", cache)
    if ua and dy and ua == dy:
        return ua, "voorlopig: UAQ en Diyanet stemmen overeen", "Beide berekeningsmethoden geven dezelfde datum; dit is geen maanwaarnemingsbesluit."
    if ua and dy:
        # No local observed decision: keep UAQ as the stable baseline, and expose the conflict.
        return ua, "voorlopig: berekende bronnen verschillen", f"UAQ: {ua.isoformat()}; Diyanet: {dy.isoformat()}. Geen Nederlandse waarnemingsbevestiging gevonden."
    estimate = ua or dy or _fallback_hijridate(year, month, day)
    if estimate:
        source = "UAQ" if ua else ("Diyanet" if dy else "hijridate/Umm al-Qura-fallback")
        return estimate, f"voorlopig: alleen {source} beschikbaar", "Geen RHCN-bekendmaking en geen volledige bronconsensus beschikbaar."
    return None, "onbekend", "Geen betrouwbare datumbron beschikbaar."


def get_islamic_events(start_year: int, end_year: int) -> list[dict]:
    """Create Islamic events for the requested Gregorian year range."""
    memo_key = (start_year, end_year)
    if memo_key in _EVENTS_MEMO:
        return _EVENTS_MEMO[memo_key]
    cache = _load_cache()
    rhcn_months = _parse_rhcn_feed(cache)
    first_hijri = Gregorian(start_year, 1, 1).to_hijri().year - 1
    last_hijri = Gregorian(end_year, 12, 31).to_hijri().year + 1
    events = []

    for hijri_year in range(first_hijri, last_hijri + 1):
        ramadan, ramadan_status, ramadan_note = _choose_date(hijri_year, 9, 1, rhcn_months, cache)
        shawwal, eid_status, eid_note = _choose_date(hijri_year, 10, 1, rhcn_months, cache)
        dhul_hijjah_10, hajj_status, hajj_note = _choose_date(hijri_year, 12, 10, rhcn_months, cache)

        if ramadan and shawwal and start_year <= ramadan.year <= end_year:
            days = (shawwal - ramadan).days
            if 29 <= days <= 31:
                end = shawwal - timedelta(days=1)
                title = (
                    f"Ramadan ({ramadan.day} { _dutch_month(ramadan.month) } t/m "
                    f"{end.day} { _dutch_month(end.month) } · {days} dagen)"
                )
                events.append({
                    "title": title, "date": ramadan, "duration": 1,
                    "uid": f"islamic-ramadan-{hijri_year}@dutch-holidays",
                    "description": _description(
                        hijri_year,
                        ramadan_status,
                        f"{ramadan_note} Start Ramadan. Shawwal: {eid_status}. {eid_note}",
                        "Start Ramadan",
                    ),
                })
            else:
                LOGGER.warning("Unexpected Ramadan length for Hijri %s: %s days; skipped", hijri_year, days)

        if shawwal and start_year <= shawwal.year <= end_year:
            events.append({
                "title": "Suikerfeest", "date": shawwal, "duration": 2,
                "uid": f"islamic-eid-al-fitr-{hijri_year}@dutch-holidays",
                "description": _description(hijri_year, eid_status, eid_note, "1 Shawwal / Eid al-Fitr"),
            })

        if dhul_hijjah_10 and start_year <= dhul_hijjah_10.year <= end_year:
            events.append({
                "title": "Offerfeest", "date": dhul_hijjah_10, "duration": 5,
                "uid": f"islamic-eid-al-adha-{hijri_year}@dutch-holidays",
                "description": _description(hijri_year, hajj_status, hajj_note, "10 Dhul Hijjah / Eid al-Adha"),
            })

    _save_cache(cache)
    _EVENTS_MEMO[memo_key] = events
    return events


def _description(year: int, status: str, note: str, occasion: str) -> str:
    lines = [
        f"{occasion} · Hijri-jaar {year} AH.",
        f"Status: {status}.",
        "Referentieplaats: Amersfoort, Nederland; tijdzone: Europe/Amsterdam.",
        f"RHCN-bekendmakingen: {RHCN_ANNOUNCEMENTS}",
        f"RHCN iCal-bron: {RHCN_FEED}",
        "AlAdhan-kalenderberekeningen: https://aladhan.com/islamic-calendar-api",
    ]
    if note:
        lines.append(note)
    lines.append("Een berekende datum is een verwachting, geen religieuze bevestiging.")
    return "\n".join(lines)


def _dutch_month(month: int) -> str:
    return (
        "januari februari maart april mei juni juli augustus september oktober november december"
        .split()[month - 1]
    )
