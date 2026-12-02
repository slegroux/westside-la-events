"""
Shared helpers for the LA museum scrapers (MOCA, The Broad, CAAM, JANM, Autry,
Natural History Museum, La Brea Tar Pits, GRAMMY Museum, LA Plaza).

These sources all publish a date and a clock time as free text ("Dec 5, 2026",
"7:00 - 9:00 p.m.", "5pm–8pm"), so the date/time parsing lives here once, along
with a base class that holds a fixed venue, a request time budget and the
upcoming-only rule.
"""
import re
import time
from datetime import date, datetime, timedelta
from typing import Optional, Tuple

from .base import BaseScraper, DeadlineSession

_MONTHS = ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')
_MONTH_NUM = {m: i + 1 for i, m in enumerate(_MONTHS)}
_MONTH_RE = '|'.join(_MONTHS)
_WEEKDAY_RE = r'(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s+)?'

# "December 04, 2026", "Dec 7—13, 2026", "Feb 25–Mar 7, 2027",
# "Friday, Jan 15 - Wednesday, Jan 20, 2027". The year follows the last date.
_DATE_RE = re.compile(
    rf'{_WEEKDAY_RE}({_MONTH_RE})[a-z]*\.?\s+(\d{{1,2}})'
    rf'(?:\s*[–—-]\s*{_WEEKDAY_RE}(?:({_MONTH_RE})[a-z]*\.?\s+)?(\d{{1,2}}))?'
    r',?\s+(\d{4})',
    re.I,
)

_CLOCK = r'(\d{1,2})(?::(\d{2}))?'
_RANGE_RE = re.compile(
    rf'{_CLOCK}\s*(?:([ap])\.?m\.?)?\s*(?:[–—-]|to)\s*{_CLOCK}\s*([ap])\.?m\.?',
    re.I,
)
_SINGLE_RE = re.compile(rf'{_CLOCK}\s*([ap])\.?m\.?', re.I)
# AP style writes 12 o'clock as words: "noon–4 p.m."
_NOON_RE = re.compile(r'\bnoon\b', re.I)
_MIDNIGHT_RE = re.compile(r'\bmidnight\b', re.I)


def parse_dates(text: str) -> Optional[Tuple[date, Optional[date]]]:
    """(start, end) of the first dated phrase in text; end is None for one day."""
    m = _DATE_RE.search(text or '')
    if not m:
        return None
    mon1, day1, mon2, day2, year = m.groups()
    try:
        start = date(int(year), _MONTH_NUM[mon1[:3].lower()], int(day1))
        if not day2:
            return start, None
        end_month = _MONTH_NUM[(mon2 or mon1)[:3].lower()]
        end = date(int(year), end_month, int(day2))
    except ValueError:
        return None
    if end < start:
        # "Dec 28 - Jan 3, 2027": the start belongs to the previous year.
        start = start.replace(year=start.year - 1)
    return start, end


def _to_24h(hour: int, minute: Optional[str], meridiem: str) -> Tuple[int, int]:
    hour = hour % 12
    if meridiem.lower() == 'p':
        hour += 12
    return hour, int(minute or 0)


def parse_times(text: str) -> Tuple[Optional[Tuple[int, int]], Optional[Tuple[int, int]]]:
    """((h, m) start, (h, m) end) from clock text; either may be None.

    The start of a range often omits its am/pm ("10-11 a.m.", "7:00 - 9:00 p.m."),
    so it borrows the end's and flips to the other half of the day when that
    would put it after the end ("11-1 p.m." starts at 11 am).
    """
    text = _NOON_RE.sub('12 p.m.', text or '')
    text = _MIDNIGHT_RE.sub('12 a.m.', text)
    m = _RANGE_RE.search(text)
    if m:
        h1, m1, ap1, h2, m2, ap2 = m.groups()
        end = _to_24h(int(h2), m2, ap2)
        if ap1:
            start = _to_24h(int(h1), m1, ap1)
        else:
            start = _to_24h(int(h1), m1, ap2)
            if start > end:
                start = _to_24h(int(h1), m1, 'a' if ap2.lower() == 'p' else 'p')
        # An end past midnight ("10 p.m.-midnight") is dropped, not stored before the start.
        return start, (end if end > start else None)
    m = _SINGLE_RE.search(text)
    if m:
        # A lone time right after a dash (" - 9:00 p.m.") is an end, not a start.
        if re.search(r'[–—-]\s*$', text[:m.start()]):
            return None, None
        return _to_24h(int(m.group(1)), m.group(2), m.group(3)), None
    return None, None


def next_occurrence(month: int, day: int, today: Optional[date] = None,
                    max_months_ahead: int = 10) -> Optional[date]:
    """First month/day on or after yesterday; None if that is over 10 months out."""
    today = today or date.today()
    floor = today - timedelta(days=1)
    for year in (today.year, today.year + 1):
        try:
            candidate = date(year, month, day)
        except ValueError:
            continue
        if candidate >= floor:
            horizon = today + timedelta(days=30 * max_months_ahead)
            return candidate if candidate <= horizon else None
    return None


class MuseumScraper(BaseScraper):
    """Base for a single-venue museum scraper.

    Subclasses set the VENUE_* constants (coordinates checked against the street
    address once, so nothing geocodes per event) and REGION where the venue is
    outside the Westside box.
    """

    VENUE_NAME = ''
    VENUE_ADDRESS = ''
    VENUE_LAT = 0.0
    VENUE_LNG = 0.0

    # The runner kills a scraper at 120 s and discards what it collected, so
    # paging stops once this much time has passed and keeps what it has.
    SCRAPE_BUDGET_SECONDS = 80

    def __init__(self, source_name: str):
        super().__init__(source_name)
        self._deadline = float('inf')
        self.session = DeadlineSession(self.session, self)

    def _start_budget(self) -> None:
        self._deadline = time.monotonic() + self.SCRAPE_BUDGET_SECONDS

    def _over_budget(self) -> bool:
        return time.monotonic() >= self._deadline

    @staticmethod
    def combine(day: date, clock: Optional[Tuple[int, int]]) -> datetime:
        """Naive LA-local datetime; a missing clock time means midnight."""
        hour, minute = clock or (0, 0)
        return datetime(day.year, day.month, day.day, hour, minute)

    @staticmethod
    def is_upcoming(start: datetime, end: Optional[datetime] = None,
                    has_time: bool = True, now: Optional[datetime] = None) -> bool:
        """Keep an event until it is over: a range until its last day, a timed
        event until its start, a date-only event for the whole day."""
        now = now or datetime.now()
        if end is not None:
            return end.date() >= now.date()
        if has_time:
            return start >= now
        return start.date() >= now.date()

    def make_event(self, title: str, start: datetime, url: str, *,
                   end: Optional[datetime] = None, description: str = '',
                   venue_name: Optional[str] = None, address: Optional[str] = None,
                   latitude: Optional[float] = None, longitude: Optional[float] = None,
                   **kwargs):
        """create_event at this scraper's fixed venue unless another is given."""
        use_default = venue_name is None
        return self.create_event(
            title=title,
            description=description,
            venue_name=self.VENUE_NAME if use_default else venue_name,
            address=self.VENUE_ADDRESS if address is None and use_default else (address or ''),
            event_date=start,
            end_date=end,
            url=url,
            latitude=self.VENUE_LAT if latitude is None and use_default else latitude,
            longitude=self.VENUE_LNG if longitude is None and use_default else longitude,
            **kwargs,
        )
