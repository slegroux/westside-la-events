"""
Shared base for the Hollywood-area comedy club scrapers (Comedy Store, Hollywood
Improv, Laugh Factory, The Groundlings).

Each club has its own site and markup, so only the pieces they genuinely share
live here: the fixed-venue event construction (category Comedy, venue
coordinates passed so nothing is geocoded), clock-time parsing, and the
resolution of year-less "Dec 2" style dates.
"""
import re
from datetime import date, datetime, time, timedelta
from typing import Optional

from .base import BaseScraper
from src.data.models import Event

MONTHS = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
    'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12,
}
WEEKDAYS = {
    'mon': 0, 'tue': 1, 'wed': 2, 'thu': 3, 'fri': 4, 'sat': 5, 'sun': 6,
}

# "7:30 PM", "5:15pm", "8pm"
CLOCK_RE = re.compile(r'(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\b', re.I)

# A year-less date further ahead than this is more likely a misread than a
# real listing, so it is rejected rather than guessed.
MAX_AHEAD_DAYS = 300


def month_number(name: str) -> Optional[int]:
    return MONTHS.get((name or '')[:3].lower())


def parse_clock(text: str) -> Optional[time]:
    """First clock time in `text` ("7:30 PM", "8pm"), or None."""
    m = CLOCK_RE.search(text or '')
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    if not (1 <= hour <= 12 and minute < 60):
        return None
    hour = hour % 12 + (12 if m.group(3).lower() == 'p' else 0)
    return time(hour, minute)


def resolve_date(month: int, day: int, weekday: Optional[str] = None,
                 today: Optional[date] = None) -> Optional[date]:
    """Next occurrence of month/day on or after yesterday.

    When the page also states the weekday ("Wed"), the year must make that
    weekday true; if none does, the date is rejected rather than guessed. A
    date more than MAX_AHEAD_DAYS away is rejected too.
    """
    today = today or datetime.now().date()
    floor = today - timedelta(days=1)
    wanted = WEEKDAYS.get((weekday or '')[:3].lower())
    for year in (today.year, today.year + 1, today.year + 2):
        try:
            candidate = date(year, month, day)
        except ValueError:
            continue
        if candidate < floor:
            continue
        if wanted is not None and candidate.weekday() != wanted:
            continue
        if (candidate - today).days > MAX_AHEAD_DAYS:
            return None
        return candidate
    return None


class ComedyClubScraper(BaseScraper):
    """Base for one comedy club: subclasses set the VENUE_* constants."""

    VENUE_NAME = ''
    VENUE_ADDRESS = ''
    VENUE_LAT = 0.0
    VENUE_LNG = 0.0

    def make_show(self, title: str, start: datetime, url: str, description: str = '',
                  image_url: str = '', sold_out: bool = False) -> Optional[Event]:
        return self.create_event(
            title=title,
            description=description,
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            url=url,
            image_url=image_url,
            category='Comedy',
            price=None,
            price_note='Sold out' if sold_out else '',
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )
