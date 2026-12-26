from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
import calendar
import hashlib
import math

import ephem
from icalendar import Calendar, Event
from hijridate import Gregorian, Hijri
from lunardate import LunarDate

from islamic_calendar import get_islamic_events


# ============================================================
# CONFIGURATION
# ============================================================

START_YEAR = 2010
END_YEAR = 2050

TIMEZONE = ZoneInfo("Europe/Amsterdam")
OUTPUT_FILE = "dutch_holidays.ics"

# Hindu festival calculations use a local Dutch reference point.
# Amersfoort is a central-NL default; change these if you want another city.
HINDU_LATITUDE = 52.1561
HINDU_LONGITUDE = 5.3878

# Screen the local Pradosh period from sunset through the next 90 minutes.
# The exact religious muhurta can differ by tradition and local panchang.
HINDU_PRADOSH_DURATION_MINUTES = 90
HINDU_TITHI_SAMPLE_STEP_MINUTES = 5

MONTHS = [
    "januari", "februari", "maart", "april", "mei", "juni",
    "juli", "augustus", "september", "oktober", "november",
    "december",
]

ISLAMIC_DATE_DESCRIPTION = (
    "De datum is gebaseerd op de Umm al-Qura-kalender. "
    "De daadwerkelijke datum kan één dag verschillen door de "
    "waarneming van de zichtbare maan. Dit kan ook verschillen "
    "tussen landen en islamitische gemeenschappen, waaronder Nederland."
)


# ============================================================
# CALENDAR INITIALIZATION
# ============================================================

calendar_file = Calendar()
calendar_file.add("prodid", "-//Dutch Holidays Calendar//EN")
calendar_file.add("version", "2.0")
calendar_file.add("calscale", "GREGORIAN")
calendar_file.add("X-WR-CALNAME", "Nederlandse feestdagen")
calendar_file.add("X-WR-TIMEZONE", "Europe/Amsterdam")

added_events = set()


# ============================================================
# DATE HELPERS
# ============================================================

def add_event(title, start_date, duration=1, description=None, event_uid=None):
    """Add an all-day event to the calendar."""

    if not isinstance(start_date, date):
        raise TypeError("start_date must be a datetime.date object")

    if duration < 1:
        raise ValueError("duration must be at least one day")

    event_key = (title, start_date, duration)

    if event_key in added_events:
        return

    added_events.add(event_key)

    end_date = start_date + timedelta(days=duration)

    event = Event()
    event.add("summary", title)
    event.add("dtstart", start_date)
    event.add("dtend", end_date)

    if event_uid:
        # Stable UID lets calendar clients update an existing event when its
        # date changes after a new Dutch moon-sighting announcement.
        event.add("uid", event_uid)
    else:
        unique_string = f"{title}|{start_date.isoformat()}|{duration}"
        unique_id = hashlib.sha256(unique_string.encode("utf-8")).hexdigest()
        event.add("uid", f"{unique_id}@ical-dutch-holidays")

    event.add("dtstamp", datetime.now(timezone.utc))

    if description:
        event.add("description", description)

    calendar_file.add_component(event)


def get_easter_sunday(year):
    """Calculate Easter Sunday using the Gregorian calendar."""

    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451

    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1

    return date(year, month, day)


def get_last_weekday(year, month, weekday):
    """Return the last occurrence of a weekday in a month."""

    last_day = calendar.monthrange(year, month)[1]
    result = date(year, month, last_day)

    while result.weekday() != weekday:
        result -= timedelta(days=1)

    return result


def get_nth_weekday(year, month, weekday, occurrence):
    """Return the nth occurrence of a weekday in a month."""

    first_day = date(year, month, 1)
    offset = (weekday - first_day.weekday()) % 7

    return first_day + timedelta(
        days=offset + 7 * (occurrence - 1)
    )


def get_second_weekday(year, month, weekday):
    return get_nth_weekday(year, month, weekday, 2)


def format_dutch_date(event_date):
    """Format a date in Dutch."""

    month_name = MONTHS[event_date.month - 1]

    return (
        f"{event_date.day} {month_name} {event_date.year}"
    )


# ============================================================
# ASTRONOMICAL SEASONS
# ============================================================

def get_astronomical_date(function_name, year):
    """Calculate an astronomical event and convert it to Dutch local time."""

    astronomical_function = getattr(ephem, function_name)

    # PyEphem interprets this naive datetime as UTC.
    start_of_year = ephem.Date(datetime(year, 1, 1))
    astronomical_moment = astronomical_function(start_of_year)

    utc_datetime = astronomical_moment.datetime().replace(
        tzinfo=timezone.utc
    )

    return utc_datetime.astimezone(TIMEZONE).date()


# ============================================================
# ISLAMIC HOLIDAYS
# ============================================================

def hijri_to_gregorian(hijri_year, hijri_month, hijri_day):
    """Convert a Hijri date into a Python Gregorian date."""

    gregorian_date = Hijri(
        hijri_year,
        hijri_month,
        hijri_day
    ).to_gregorian()

    return date(
        gregorian_date.year,
        gregorian_date.month,
        gregorian_date.day
    )


def add_islamic_events(year):
    """Add consensus-based Dutch Islamic dates with stable event identifiers.

    The source module combines official Dutch RHCN month-start announcements
    with AlAdhan UAQ and DIYANET calculations. Calculations remain provisional.
    """
    # The complete range is generated once per run; only add events belonging
    # to this Gregorian year in the existing yearly loop.
    for islamic_event in get_islamic_events(START_YEAR, END_YEAR):
        if islamic_event["date"].year != year:
            continue
        add_event(
            islamic_event["title"],
            islamic_event["date"],
            duration=islamic_event["duration"],
            description=islamic_event["description"],
            event_uid=islamic_event["uid"],
        )


# ============================================================
# HINDU HOLIDAYS (HOLI PHAGWA AND DIVALI)
# ============================================================

def get_local_sunset(event_date):
    """Return local sunset for the configured Dutch reference location."""

    observer = ephem.Observer()
    observer.lat = str(HINDU_LATITUDE)
    observer.lon = str(HINDU_LONGITUDE)
    # Approximate apparent sunset: centre of the Sun at about -0.833 degrees.
    observer.horizon = "-0:50"

    local_noon = datetime.combine(
        event_date,
        time(12, 0),
        tzinfo=TIMEZONE
    )
    utc_noon = local_noon.astimezone(timezone.utc).replace(tzinfo=None)
    observer.date = ephem.Date(utc_noon)

    sunset = observer.next_setting(ephem.Sun(), use_center=True)
    sunset_utc = sunset.datetime().replace(tzinfo=timezone.utc)
    return sunset_utc.astimezone(TIMEZONE)


def get_moon_sun_elongation_degrees(moment_utc):
    """Return geocentric ecliptic Moon-Sun elongation in degrees (0..360)."""

    moment = ephem.Date(
        moment_utc.astimezone(timezone.utc).replace(tzinfo=None)
    )
    sun = ephem.Sun(moment)
    moon = ephem.Moon(moment)

    sun_longitude = float(ephem.Ecliptic(sun).lon)
    moon_longitude = float(ephem.Ecliptic(moon).lon)

    return math.degrees(
        (moon_longitude - sun_longitude) % (2 * math.pi)
    )


def tithi_is_active(elongation_degrees, tithi):
    """Check the phase-angle interval for Purnima (15) or Amavasya (30)."""

    if tithi == 15:  # Shukla Purnima: 168° up to (but not including) 180°.
        return 168.0 <= elongation_degrees < 180.0

    if tithi == 30:  # Krishna Amavasya: 348° up to (but not including) 360°.
        return 348.0 <= elongation_degrees < 360.0

    raise ValueError("Only tithi 15 (Purnima) and 30 (Amavasya) are supported")


def is_tithi_present_during_pradosh(event_date, tithi):
    """Return True if the requested tithi occurs during the local evening window.

    The window is sampled from local sunset through the configured Pradosh
    interval. This is a practical astronomical rule, not a complete
    replacement for every regional panchang rule (for example Bhadra rules).
    """

    sunset = get_local_sunset(event_date)
    duration = HINDU_PRADOSH_DURATION_MINUTES
    step = HINDU_TITHI_SAMPLE_STEP_MINUTES

    for minute in range(0, duration + 1, step):
        moment = sunset + timedelta(minutes=minute)
        elongation = get_moon_sun_elongation_degrees(moment)

        if tithi_is_active(elongation, tithi):
            return True

    return False


def find_pradosh_tithi_dates(year, start_month, start_day, end_month, end_day, tithi):
    """Find dates in a seasonal window when a tithi occurs during Pradosh."""

    search_date = date(year, start_month, start_day)
    last_date = date(year, end_month, end_day)
    matches = []

    while search_date <= last_date:
        try:
            if is_tithi_present_during_pradosh(search_date, tithi):
                matches.append(search_date)
        except (ValueError, ephem.AlwaysUpError, ephem.NeverUpError) as error:
            print(
                f"Warning: Could not calculate local sunset for "
                f"{search_date}: {error}"
            )

        search_date += timedelta(days=1)

    return matches


def add_hindu_events(year):
    """Add Holi Phagwa and Divali using local tithi-at-Pradosh calculations.

    Holi Phagwa is placed on the day after the evening when Purnima is
    present in the local Pradosh window. Divali is placed on the date when
    Amavasya is present in that window. Holika Dahan is intentionally omitted.
    """

    reference_location = (
        f"{HINDU_LATITUDE:.4f} N, {HINDU_LONGITUDE:.4f} E, Europe/Amsterdam"
    )
    calculation_note = (
        "Astronomisch berekend met de lokale maan-tithi tijdens het "
        f"Pradosh-venster in {reference_location}. "
        "Regionale hindoeïstische panchang-regels kunnen incidenteel één dag "
        "verschillen; controleer belangrijke vieringen bij de lokale mandir."
    )

    # Holi falls on the day following the evening with Purnima during Pradosh.
    holi_candidates = find_pradosh_tithi_dates(
        year, 2, 15, 4, 15, tithi=15
    )

    if holi_candidates:
        holika_dahan_evening = holi_candidates[0]
        holi_date = holika_dahan_evening + timedelta(days=1)

        if len(holi_candidates) > 1:
            print(
                f"Warning: Multiple Purnima/Pradosh dates found for {year}: "
                f"{', '.join(d.isoformat() for d in holi_candidates)}. "
                "The first date is used; verify against a local panchang."
            )

        if holi_date.year == year:
            add_event(
                "Holi Phagwa",
                holi_date,
                description=calculation_note
            )
    else:
        print(f"Warning: No Purnima/Pradosh date found for Holi in {year}.")

    # Divali is observed when Amavasya is present during the local Pradosh.
    divali_candidates = find_pradosh_tithi_dates(
        year, 10, 15, 11, 15, tithi=30
    )

    if divali_candidates:
        divali_date = divali_candidates[0]

        if len(divali_candidates) > 1:
            print(
                f"Warning: Multiple Amavasya/Pradosh dates found for {year}: "
                f"{', '.join(d.isoformat() for d in divali_candidates)}. "
                "The first date is used; verify against a local panchang."
            )

        if divali_date.year == year:
            add_event(
                "Divali",
                divali_date,
                description=calculation_note
            )
    else:
        print(f"Warning: No Amavasya/Pradosh date found for Divali in {year}.")


# ============================================================
# YEARLY EVENT GENERATION
# ============================================================

for year in range(START_YEAR, END_YEAR + 1):

    # --------------------------------------------------------
    # Fixed annual events
    # --------------------------------------------------------

    fixed_events = [
        ("Nieuwjaarsdag 🎆", date(year, 1, 1)),
        ("Driekoningen", date(year, 1, 6)),
        ("Valentijnsdag", date(year, 2, 14)),
        ("Complimentendag", date(year, 3, 1)),
        ("World Backup Day", date(year, 3, 31)),
        ("Dag van de Arbeid", date(year, 5, 1)),
        ("Dodenherdenking 🇳🇱", date(year, 5, 4)),
        ("Bevrijdingsdag 🇳🇱", date(year, 5, 5)),
        ("Keti Koti", date(year, 7, 1)),
        ("Formeel einde Tweede Wereldoorlog 🇳🇱", date(year, 8, 15)),
        ("Halloween 🎃", date(year, 10, 31)),
        ("Sint Maarten", date(year, 11, 11)),
        ("Vrijgezellendag", date(year, 11, 11)),
        ("Sinterklaas", date(year, 12, 5)),
        ("Eerste kerstdag", date(year, 12, 25)),
        ("Tweede kerstdag", date(year, 12, 26)),
        ("Oudjaarsdag", date(year, 12, 31)),
    ]

    for title, event_date in fixed_events:
        add_event(title, event_date)

    # Leap day
    if calendar.isleap(year):
        add_event("Schrikkeldag", date(year, 2, 29))

    # --------------------------------------------------------
    # King's Day and Queen's Day
    # --------------------------------------------------------

    if year <= 2013:
        kings_day = date(year, 4, 30)

        if kings_day.weekday() == 6:
            kings_day -= timedelta(days=1)

        add_event("Koninginnedag 🇳🇱🔸", kings_day)

    else:
        kings_day = date(year, 4, 27)

        if kings_day.weekday() == 6:
            kings_day -= timedelta(days=1)

        add_event("Koningsdag 🇳🇱🔸", kings_day)

    # --------------------------------------------------------
    # Royal birthdays and historical titles
    # --------------------------------------------------------

    if year <= 2013:
        add_event(
            "Verjaardag van Koningin Beatrix 🇳🇱🔸",
            date(year, 1, 31)
        )

        add_event(
            "Verjaardag van Prins Willem-Alexander 🇳🇱🔸",
            date(year, 4, 27)
        )

    else:
        add_event(
            "Verjaardag van Prinses Beatrix 🇳🇱🔸",
            date(year, 1, 31)
        )

        add_event(
            "Verjaardag van Koning Willem-Alexander 🇳🇱🔸",
            date(year, 4, 27)
        )

    if year <= 2012:
        add_event(
            "Verjaardag van Prinses Máxima 🇳🇱🔸",
            date(year, 5, 17)
        )
    else:
        add_event(
            "Verjaardag van Koningin Máxima 🇳🇱🔸",
            date(year, 5, 17)
        )

    add_event(
        "Verjaardag van Prinses Amalia 🇳🇱🔸",
        date(year, 12, 7)
    )

    # --------------------------------------------------------
    # Daylight saving time
    # --------------------------------------------------------

    summer_time_start = get_last_weekday(year, 3, 6)
    winter_time_start = get_last_weekday(year, 10, 6)

    add_event(
        "Zomertijd 🕑",
        summer_time_start,
        description=(
            "De klok gaat één uur vooruit om 2.00 uur in de nacht."
        )
    )

    add_event(
        "Wintertijd 🕒",
        winter_time_start,
        description=(
            "De klok gaat één uur achteruit om 3.00 uur in de nacht."
        )
    )

    # --------------------------------------------------------
    # Meteorological seasons
    # --------------------------------------------------------

    add_event("Meteorologische lente", date(year, 3, 1))
    add_event("Meteorologische zomer", date(year, 6, 1))
    add_event("Meteorologische herfst", date(year, 9, 1))
    add_event("Meteorologische winter", date(year, 12, 1))

    # --------------------------------------------------------
    # Astronomical seasons
    # --------------------------------------------------------

    astronomical_seasons = [
        ("Astronomische lente", "next_vernal_equinox"),
        ("Astronomische zomer", "next_summer_solstice"),
        ("Astronomische herfst", "next_autumnal_equinox"),
        ("Astronomische winter", "next_winter_solstice"),
    ]

    for title, function_name in astronomical_seasons:
        try:
            event_date = get_astronomical_date(
                function_name,
                year
            )
            add_event(title, event_date)

        except (AttributeError, ValueError) as error:
            print(
                f"Warning: Could not calculate {title} "
                f"for {year}: {error}"
            )

    # --------------------------------------------------------
    # Easter and related holidays
    # --------------------------------------------------------

    easter = get_easter_sunday(year)

    add_event(
        "Carnaval",
        easter - timedelta(days=49),
        duration=3
    )

    add_event(
        "Vastenavond",
        easter - timedelta(days=47)
    )

    add_event(
        "Aswoensdag",
        easter - timedelta(days=46)
    )

    add_event(
        "Witte donderdag",
        easter - timedelta(days=3)
    )

    add_event(
        "Goede Vrijdag",
        easter - timedelta(days=2)
    )

    add_event(
        "Stille zaterdag",
        easter - timedelta(days=1)
    )

    add_event("Eerste paasdag", easter)

    add_event(
        "Tweede paasdag",
        easter + timedelta(days=1)
    )

    add_event(
        "Hemelvaartsdag",
        easter + timedelta(days=39)
    )

    add_event(
        "Eerste pinksterdag",
        easter + timedelta(days=49)
    )

    add_event(
        "Tweede pinksterdag",
        easter + timedelta(days=50)
    )

    # --------------------------------------------------------
    # Dutch and international observances
    # --------------------------------------------------------

    add_event(
        "Biddag voor Gewas en Arbeid",
        get_nth_weekday(year, 3, 2, 2)
    )

    add_event(
        "Dankdag voor Gewas en Arbeid",
        get_nth_weekday(year, 11, 2, 1)
    )

    add_event(
        "Dag van de Zorg",
        date(year, 5, 12)
    )

    add_event(
        "Earth Hour",
        get_last_weekday(year, 3, 5)
    )

    add_event(
        "Veteranendag 🇳🇱",
        get_last_weekday(year, 6, 5)
    )

    add_event(
        "Burendag",
        get_nth_weekday(year, 9, 5, 4)
    )

    add_event(
        "Paarse Vrijdag",
        get_second_weekday(year, 12, 4)
    )

    add_event(
        "National Ugly Christmas Sweater Day",
        get_nth_weekday(year, 12, 4, 3)
    )

    # --------------------------------------------------------
    # New international and Dutch observances
    # --------------------------------------------------------

    # International Women's Day
    add_event(
        "Internationale Vrouwendag",
        date(year, 3, 8)
    )

    # Saint Patrick's Day
    add_event(
        "Saint Patrick's Day",
        date(year, 3, 17)
    )

    # Secretary's Day: third Thursday of April
    add_event(
        "Secretaressedag",
        get_nth_weekday(year, 4, 3, 3)
    )

    # Mother's Day: second Sunday of May
    add_event(
        "Moederdag",
        get_nth_weekday(year, 5, 6, 2)
    )

    # Father's Day: third Sunday of June
    add_event(
        "Vaderdag",
        get_nth_weekday(year, 6, 6, 3)
    )

    # Prinsjesdag: third Tuesday of September
    add_event(
        "Prinsjesdag 🇳🇱",
        get_nth_weekday(year, 9, 1, 3)
    )

    # World Animal Day
    add_event(
        "Dierendag",
        date(year, 10, 4)
    )

    # World Teachers' Day
    add_event(
        "Dag van de Leraar",
        date(year, 10, 5)
    )

    # National Coming Out Day
    add_event(
        "National Coming Out Day",
        date(year, 10, 11)
    )

    # International Men's Day
    add_event(
        "Internationale Mannendag",
        date(year, 11, 19)
    )

    # Kingdom Day
    add_event(
        "Koninkrijksdag 🇳🇱",
        date(year, 12, 15)
    )

    # --------------------------------------------------------
    # Thanksgiving and shopping days
    # --------------------------------------------------------

    thanksgiving = get_nth_weekday(year, 11, 3, 4)

    add_event("Thanksgiving", thanksgiving)

    add_event(
        "Black Friday",
        thanksgiving + timedelta(days=1)
    )

    add_event(
        "Cyber Monday",
        thanksgiving + timedelta(days=4)
    )

    # --------------------------------------------------------
    # Chinese New Year
    # --------------------------------------------------------

    try:
        chinese_new_year = LunarDate(
            year, 1, 1
        ).toSolarDate()

        add_event(
            "Chinees Nieuwjaar",
            chinese_new_year
        )

    except ValueError as error:
        print(
            f"Warning: Could not calculate Chinese New Year "
            f"for {year}: {error}"
        )

    # --------------------------------------------------------
    # Hindu holidays
    # --------------------------------------------------------

    add_hindu_events(year)

    # --------------------------------------------------------
    # Islamic holidays
    # --------------------------------------------------------

    add_islamic_events(year)


# ============================================================
# SAVE CALENDAR
# ============================================================

with open(OUTPUT_FILE, "wb") as output_file:
    output_file.write(calendar_file.to_ical())

print("Calendar successfully generated.")
print(f"Output file: {OUTPUT_FILE}")
print(f"Year range: {START_YEAR}-{END_YEAR}")
print(f"Number of events: {len(added_events)}")
