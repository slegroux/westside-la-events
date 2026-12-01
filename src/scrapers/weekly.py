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

_CLOCK_RE = re.compile(r'\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\b', re.I)


def la_now() -> datetime:
    """Current LA wall-clock time as a naive datetime."""
    return datetime.now(LA_TZ).replace(tzinfo=None)


def parse_clock(text: str) -> Optional[tuple]:
    """First '8pm' / '8:30 pm' in text as (hour24, minute), or None."""
    for match in _CLOCK_RE.finditer(text or ''):
        hour12, minute = int(match.group(1)), int(match.group(2) or 0)
        if not 1 <= hour12 <= 12 or minute > 59:
            continue
        hour = hour12 % 12
        if match.group(3).lower() == 'p':
            hour += 12
        return hour, minute
    return None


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
