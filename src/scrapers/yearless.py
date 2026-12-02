"""
Shared parsing for sources that print dates and times without a year.

Several music venues write "Fri. Dec 04", "Friday 12/4" or "Wednesday,
December 2nd - 9:30" and never a year. The rule for those lives here, once:

* The year is the next occurrence of that month/day on or after yesterday
  (LA time), so an event that is today or just ended still resolves.
* A date more than ~10 months ahead is rejected rather than guessed. That is
  what a date printed for a past event looks like after rolling forward.
* When the source also prints the weekday, the resolved date has to fall on it.
  A mismatch means a typo on the venue's page (or an archived entry), and the
  date is rejected instead of silently moved.

The module also parses clock times ("8pm", "7:00 PM", "8 - 10pm"), since the
same sources write those loosely too.
"""
import re
from datetime import date, datetime, time, timedelta
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

LA_TZ = ZoneInfo('America/Los_Angeles')

# ~10 months. Anything further out is treated as a mis-dated past event.
MAX_DAYS_AHEAD = 304

_MONTHS = {
    'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6,
    'july': 7, 'august': 8, 'september': 9, 'october': 10, 'november': 11,
    'december': 12,
}
_MONTH_LOOKUP = {name: n for name, n in _MONTHS.items()}
_MONTH_LOOKUP.update({name[:3]: n for name, n in _MONTHS.items()})
_MONTH_LOOKUP['sept'] = 9

_WEEKDAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
_WEEKDAY_LOOKUP = {name: i for i, name in enumerate(_WEEKDAYS)}
_WEEKDAY_LOOKUP.update({name[:3]: i for i, name in enumerate(_WEEKDAYS)})
_WEEKDAY_LOOKUP.update({'tues': 1, 'weds': 2, 'thur': 3, 'thurs': 3})

_WEEKDAY_RE = re.compile(r'\b([A-Za-z]{3,9})\b\.?')
_NAMED_DATE_RE = re.compile(r'\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b')
_NUMERIC_DATE_RE = re.compile(r'\b(\d{1,2})/(\d{1,2})\b')

_TIME_RE = re.compile(
    r'(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m?\.?'
    r'(?:\s*[-–—]\s*(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m?\.?)?'
    r'|'
    r'(\d{1,2})(?::(\d{2}))?'
    r'(?:\s*[-–—]\s*(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m?\.?)?',
    re.I,
)


def la_now() -> datetime:
    """Naive LA-local 'now', the shape stored event datetimes use."""
    return datetime.now(LA_TZ).replace(tzinfo=None)


def resolve_yearless(month: int, day: int, today: Optional[date] = None,
                     weekday: Optional[int] = None) -> Optional[date]:
    """Next occurrence of month/day on or after yesterday, or None.

    None when the date does not exist, is more than MAX_DAYS_AHEAD out, or
    (when ``weekday`` is given, Monday=0) falls on a different weekday.
    """
    today = today or la_now().date()
    earliest = today - timedelta(days=1)
    for year in (earliest.year, earliest.year + 1):
        try:
            candidate = date(year, month, day)
        except ValueError:
            continue  # e.g. Feb 29 in a common year
        if candidate >= earliest:
            break
    else:
        return None
    if candidate > today + timedelta(days=MAX_DAYS_AHEAD):
        return None
    if weekday is not None and candidate.weekday() != weekday:
        return None
    return candidate


def parse_yearless_date(text: str, today: Optional[date] = None) -> Optional[date]:
    """Resolve a year-less date written in ``text``.

    Understands "Fri. Dec 04", "Fri, December 4", "Wednesday, December 2nd" and
    "Friday 12/4". A weekday found in the text is used to check the result.
    """
    text = text or ''
    weekday = None
    for m in _WEEKDAY_RE.finditer(text):
        weekday = _WEEKDAY_LOOKUP.get(m.group(1).lower())
        if weekday is not None:
            break

    month_day = None
    for m in _NAMED_DATE_RE.finditer(text):
        month = _MONTH_LOOKUP.get(m.group(1).lower())
        if month:
            month_day = (month, int(m.group(2)))
            break
    if month_day is None:
        m = _NUMERIC_DATE_RE.search(text)
        if m:
            month_day = (int(m.group(1)), int(m.group(2)))
    if month_day is None:
        return None
    if not 1 <= month_day[0] <= 12:
        return None
    return resolve_yearless(month_day[0], month_day[1], today, weekday)


def _hour24(hour: int, meridiem: str) -> int:
    return hour % 12 + (12 if meridiem == 'p' else 0)


def parse_time_range(text: str, default_pm: bool = True) -> Optional[Tuple[time, Optional[time]]]:
    """Start (and end, when stated) of a loosely written clock time.

    "8pm", "7:00 PM", "8 - 10pm" and "12-8PM" are understood. A meridiem on
    only the end applies to the start too ("8 - 10pm"), unless that would put
    the start after the end ("11-8PM" starts at 11 am). With no meridiem at all
    ("9:30") the time is read as evening when ``default_pm`` is set (these are
    nightclub listings) and rejected otherwise. An end at or before the start
    is dropped. Returns None when no valid time is found at the start of text.
    """
    m = _TIME_RE.match((text or '').strip())
    if not m:
        return None
    g = m.groups()
    if g[0] is not None:
        sh, sm, smer, eh, em, emer = g[0], g[1], g[2], g[3], g[4], g[5]
    else:
        sh, sm, smer, eh, em, emer = g[6], g[7], None, g[8], g[9], g[10]

    sh = int(sh)
    smin = int(sm or 0)
    if not (1 <= sh <= 12 and smin < 60):
        return None
    inferred = False
    if smer is None:
        smer = emer.lower() if emer else ('p' if default_pm else None)
        inferred = True
    if smer is None:
        return None
    smer = smer.lower()
    start = time(_hour24(sh, smer), smin)

    end = None
    if eh is not None:
        eh = int(eh)
        emin = int(em or 0)
        if 1 <= eh <= 12 and emin < 60:
            emer = (emer or smer).lower()
            end = time(_hour24(eh, emer), emin)
            if inferred and emer == smer and start > end:
                if smer == 'p' and start.hour >= 12:
                    # "11-8PM": an 11 pm start would follow the end, so 11 am.
                    start = time(start.hour - 12, start.minute)
                elif smer == 'a' and start.hour < 12:
                    # "10-2am": the night runs past midnight, so a 10 pm start.
                    start = time(start.hour + 12, start.minute)
    if end is not None and end <= start:
        end = None
    return start, end
