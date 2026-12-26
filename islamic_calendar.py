"""Islamitische feestdagen voor de Nederlandse kalender."""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

import requests
from icalendar import Calendar
from hijridate import Gregorian, Hijri

LOGGER = logging.getLogger(__name__)
_EVENTS_MEMO = {}
TIMEZONE = ZoneInfo("Europe/Amsterdam")
CACHE_PATH = Path("data/islamic_dates.json")
OVERRIDES_PATH = Path("data/islamic_overrides.json")
ALADHAN_BASE = "https://api.aladhan.com/v1"
RHCN_FEED = "https://www5.roeyatehilaal.nl/v1/calendar.ics?spelling=urdu&lang=nl"
CACHE_MAX_AGE_DAYS = 30
TIMEOUT_SECONDS = 20

MONTH_ALIASES = {
    1: ("muharram", "moharram"),
    2: ("safar",),
    3: ("rabi ul awwal", "rabi al-awwal", "rabbi-ul-awwal", "rabiulawwal"),
    4: ("rabi ul aakhir", "rabi al-thani", "rabi us sani", "rabi-us-sani"),
    5: ("jamadi ul awwal", "jumada al-awwal"),
    6: ("jamadi ul aakhir", "jumada al-akhirah", "jamada al-akhir"),
    7: ("rajab", "radjal"),
    8: ("shaban", "sha'ban", "shaaban"),
    9: ("ramadan", "ramzan", "ramaḍān"),
    10: ("shawwal", "shawal"),
    11: ("dhul qidah", "dhu al-qidah", "zulqadah", "zilqadah"),
    12: ("dhul hijjah", "dhu al-hijjah", "zulhijjah", "zil-hijjah"),
}


def _today() -> date:
    return datetime.now(TIMEZONE).date()


def _load_cache() -> dict:
    empty = {"schema_version": 1, "api": {}, "rhcn": {}, "locked": {}}
    if not CACHE_PATH.exists():
        return empty
    try:
        data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        if data.get("schema_version") != 1:
            raise ValueError("unsupported cache version")
        data.setdefault("api", {})
        data.setdefault("rhcn", {})
        data.setdefault("locked", {})
        return data
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        LOGGER.warning("Cache niet leesbaar: %s", exc)
        return empty


def _save_cache(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _load_overrides() -> dict[str, date]:
    if not OVERRIDES_PATH.exists():
        return {}
    try:
        raw = json.loads(OVERRIDES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        LOGGER.warning("Overrides niet leesbaar: %s", exc)
        return {}
    if not isinstance(raw, dict):
        LOGGER.warning("Overrides moeten een JSON-object zijn")
        return {}

    overrides = {}
    for key, value in raw.items():
        if not re.fullmatch(r"14\d{2}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", str(key)):
            LOGGER.warning("Ongeldige Hijri-sleutel in overrides: %s", key)
            continue
        try:
            overrides[str(key)] = date.fromisoformat(str(value))
        except ValueError:
            LOGGER.warning("Ongeldige datum voor override %s: %s", key, value)
    return overrides


def _parse_aladhan_date(payload: dict) -> Optional[date]:
    if payload.get("code") != 200:
        return None
    raw = payload.get("data", {}).get("gregorian", {}).get("date")
    return datetime.strptime(raw, "%d-%m-%Y").date() if raw else None


def _aladhan_date(year: int, month: int, day: int, method: str, cache: dict) -> Optional[date]:
    key = f"{year}-{month:02d}-{day:02d}-{method}"
    cached = cache["api"].get(key)
    today = _today()
    if cached:
        fetched = date.fromisoformat(cached["fetched_at"])
        historical = int(cached["date"][:4]) < today.year - 1
        if historical or (today - fetched).days < CACHE_MAX_AGE_DAYS:
            return date.fromisoformat(cached["date"])

    try:
        response = requests.get(
            f"{ALADHAN_BASE}/hToG/{day:02d}-{month:02d}-{year}",
            params={"calendarMethod": method},
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": "DutchHolidayCalendar/1.0"},
        )
        response.raise_for_status()
        result = _parse_aladhan_date(response.json())
        if result:
            cache["api"][key] = {"date": result.isoformat(), "fetched_at": today.isoformat()}
            return result
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        LOGGER.warning("AlAdhan %s (%s): %s", key, method, exc)

    return date.fromisoformat(cached["date"]) if cached else None


def _normalise_text(value: str) -> str:
    value = value.lower().replace("’", "'").replace("ā", "a").replace("ī", "i").replace("ū", "u")
    return re.sub(r"\s+", " ", value).strip()


def _month_number(text: str) -> Optional[int]:
    normal = _normalise_text(text)
    for number, aliases in MONTH_ALIASES.items():
        if any(_normalise_text(alias) in normal for alias in aliases):
            return number
    return None


def _parse_rhcn_feed(cache: dict) -> dict:
    today = _today()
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
            text = " ".join(str(component.get(field, "")) for field in ("summary", "description", "categories", "location"))
            month = _month_number(text)
            year_match = re.search(r"(?<!\d)(14\d{2})(?!\d)", text)
            if month is None or not year_match:
                continue
            if not re.search(r"(?:^|\D)(?:1|01)(?:\D|$)|eerste dag|begin van", text.lower()):
                continue
            found[(int(year_match.group(1)), month)] = start_value

        if found:
            merged = dict(old.get("months", {}))
            merged.update({f"{year}-{month:02d}": day.isoformat() for (year, month), day in found.items()})
            cache["rhcn"] = {"fetched_at": today.isoformat(), "months": merged}
            return {tuple(map(int, key.split("-"))): date.fromisoformat(value) for key, value in merged.items()}
        LOGGER.warning("RHCN-feed bevat geen herkenbare maandstarts")
    except (requests.RequestException, ValueError, TypeError) as exc:
        LOGGER.warning("RHCN-feed niet opgehaald: %s", exc)

    return {
        tuple(map(int, key.split("-"))): date.fromisoformat(value)
        for key, value in old.get("months", {}).items()
    }


def _fallback_hijridate(year: int, month: int, day: int) -> Optional[date]:
    try:
        gregorian = Hijri(year, month, day).to_gregorian()
        return date(gregorian.year, gregorian.month, gregorian.day)
    except (ValueError, OverflowError):
        return None


def _choose_date(year: int, month: int, day: int, rhcn_months: dict, cache: dict, overrides: dict):
    key = f"{year}-{month:02d}-{day:02d}"

    if key in overrides:
        return overrides[key], "handmatig vastgezet", "Datum uit data/islamic_overrides.json."

    locked = cache["locked"].get(key)
    if locked:
        locked_date = date.fromisoformat(locked["date"] if isinstance(locked, dict) else locked)
        basis = locked.get("basis", "eerder gekozen datum") if isinstance(locked, dict) else "eerder gekozen datum"
        return locked_date, "historisch vastgezet", f"Basis: {basis}."

    rhcn_start = rhcn_months.get((year, month))
    if rhcn_start:
        chosen = rhcn_start + timedelta(days=day - 1)
        basis = "RHCN-kalender"
    else:
        ua = _aladhan_date(year, month, day, "UAQ", cache)
        dy = _aladhan_date(year, month, day, "DIYANET", cache)
        if ua and dy and ua == dy:
            chosen, basis = ua, "UAQ en Diyanet stemmen overeen"
        elif ua and dy:
            chosen, basis = ua, f"UAQ {ua.isoformat()}; Diyanet {dy.isoformat()} (verschil)"
        else:
            chosen = ua or dy or _fallback_hijridate(year, month, day)
            source = "UAQ" if ua else "Diyanet" if dy else "hijridate-fallback"
            basis = f"alleen {source} beschikbaar"

    if not chosen:
        return None, "onbekend", "Geen datumbron beschikbaar."

    if chosen < _today():
        cache["locked"][key] = {
            "date": chosen.isoformat(),
            "locked_at": _today().isoformat(),
            "basis": basis,
        }
        return chosen, "historisch vastgezet", f"Basis: {basis}."

    if rhcn_start:
        return chosen, "RHCN-kalender", "Nederlandse referentiebron."
    if "verschil" in basis:
        return chosen, "voorlopig · bronnen verschillen", basis
    if "stemmen overeen" in basis:
        return chosen, "voorlopig · UAQ en Diyanet eens", basis
    return chosen, "voorlopig", basis


def get_islamic_events(start_year: int, end_year: int) -> list[dict]:
    memo_key = (start_year, end_year)
    if memo_key in _EVENTS_MEMO:
        return _EVENTS_MEMO[memo_key]

    cache = _load_cache()
    overrides = _load_overrides()
    rhcn_months = _parse_rhcn_feed(cache)
    first_hijri = Gregorian(start_year, 1, 1).to_hijri().year - 1
    last_hijri = Gregorian(end_year, 12, 31).to_hijri().year + 1
    events = []

    for hijri_year in range(first_hijri, last_hijri + 1):
        ramadan, ramadan_status, ramadan_note = _choose_date(hijri_year, 9, 1, rhcn_months, cache, overrides)
        shawwal, eid_status, eid_note = _choose_date(hijri_year, 10, 1, rhcn_months, cache, overrides)
        offer, offer_status, offer_note = _choose_date(hijri_year, 12, 10, rhcn_months, cache, overrides)

        if ramadan and shawwal and start_year <= ramadan.year <= end_year:
            days = (shawwal - ramadan).days
            if 29 <= days <= 31:
                end = shawwal - timedelta(days=1)
                title = (
                    f"Ramadan ({ramadan.day} {_dutch_month(ramadan.month)} t/m "
                    f"{end.day} {_dutch_month(end.month)} · {days} dagen)"
                )
                events.append({
                    "title": title,
                    "date": ramadan,
                    "duration": 1,
                    "uid": f"islamic-ramadan-{hijri_year}@dutch-holidays",
                    "description": _description(hijri_year, "Ramadan", ramadan_status, f"{ramadan_note} Einde: {eid_status}."),
                })
            else:
                LOGGER.warning("Ramadan overgeslagen: onverwachte duur voor %s AH (%s dagen)", hijri_year, days)

        if shawwal and start_year <= shawwal.year <= end_year:
            events.append({
                "title": "Suikerfeest",
                "date": shawwal,
                "duration": 2,
                "uid": f"islamic-eid-al-fitr-{hijri_year}@dutch-holidays",
                "description": _description(hijri_year, "Suikerfeest", eid_status, eid_note),
            })

        if offer and start_year <= offer.year <= end_year:
            events.append({
                "title": "Offerfeest",
                "date": offer,
                "duration": 5,
                "uid": f"islamic-eid-al-adha-{hijri_year}@dutch-holidays",
                "description": _description(hijri_year, "Offerfeest", offer_status, offer_note),
            })

    _save_cache(cache)
    _EVENTS_MEMO[memo_key] = events
    return events


def _description(year: int, occasion: str, status: str, note: str) -> str:
    lines = [f"{occasion} · {year} AH", f"Status: {status}.", "Referentie: Amersfoort, Nederland."]
    if note:
        lines.append(f"Bron: {note}")
    return "\n".join(lines)


def _dutch_month(month: int) -> str:
    return "januari februari maart april mei juni juli augustus september oktober november december".split()[month - 1]
