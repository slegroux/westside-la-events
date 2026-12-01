"""Expansion of a weekly standing programme into dated occurrences.

Shared by the scrapers whose source only states a recurrence in words
("Every Monday ... show start at 8:30pm"), never a dated listing.
"""
import re
from datetime import datetime, timedelta
from typing import Iterable, List, Optional
from zoneinfo import ZoneInfo

WEEKDAYS = {
    'monday': 0, 'tuesday': 1, 'wednesday': 2, 'thursday': 3,
    'friday': 4, 'saturday': 5, 'sunday': 6,
}

LA_TZ = ZoneInfo('America/Los_Angeles')

_CLOCK_RE = re.compile(r'(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m', re.I)


def la_now() -> datetime:
    """Current LA wall-clock time as a naive datetime."""
    return datetime.now(LA_TZ).replace(tzinfo=None)


def parse_clock(text: str) -> Optional[tuple]:
    """First '8pm' / '8:30 pm' in text as (hour24, minute), or None."""
    match = _CLOCK_RE.search(text or '')
    if not match:
        return None
    hour = int(match.group(1)) % 12
    if match.group(3).lower() == 'p':
        hour += 12
    return hour, int(match.group(2) or 0)


def weekly_occurrences(weekdays: Iterable[int], clock: tuple, weeks: int = 8,
                       now: Optional[datetime] = None) -> List[datetime]:
    """Start times on the given weekdays over the next ``weeks`` weeks.

    Today counts only while its start time is still ahead.
    """
    now = now or la_now()
    days = set(weekdays)
    moments = []
    for offset in range(weeks * 7):
        day = (now + timedelta(days=offset)).date()
        if day.weekday() not in days:
            continue
        moment = datetime(day.year, day.month, day.day, clock[0], clock[1])
        if moment >= now:
            moments.append(moment)
    return moments
