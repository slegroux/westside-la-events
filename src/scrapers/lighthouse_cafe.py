"""
Scraper for The Lighthouse Cafe (Hermosa Beach).
Source: https://www.thelighthousecafe.net/

The home page is a Squarespace page with one text block that lists the venue's
calendar, one paragraph per day under month headings:

    <h2> December 2026
    <p>  Sunday December 6th: Jazz Brunch w/ Justin Chart Trio 10am, Superfreak
         vs M-80s (70s vs 80s) 2pm tickets: https://..., Wais (reggae) 6pm
    <p>  Monday December 7th: Wais (reggae) 4pm, Jazz Jam Session w/ Jacques Lesure 8pm

The room is multi-genre (reggae, 90s tribute nights, salsa, DJs), so each
comma-separated "<act> <time>" item is a candidate event and only those that
read as jazz (JAZZ_RE, applied to the item text) are kept. Years come from the
month headings and are checked against the stated weekday; a line whose weekday
and date disagree is skipped rather than guessed at.

Hermosa Beach is outside the Westside coverage box, so REGION is 'beyond'.
"""
import calendar
import re
from datetime import datetime, timedelta
from typing import List, Optional

from .base import BaseScraper
from .weekly import la_now
from src.data.models import Event


class LighthouseCafeScraper(BaseScraper):
    """Scraper for The Lighthouse Cafe's jazz items."""

    REGION = 'beyond'

    PAGE_URL = 'https://www.thelighthousecafe.net/'
    VENUE_NAME = 'The Lighthouse Cafe'
    VENUE_ADDRESS = '30 Pier Ave, Hermosa Beach, CA 90254'
    VENUE_LAT = 33.8619437
    VENUE_LNG = -118.4010574

    JAZZ_RE = re.compile(
        r'\b(jazz|swing|big band|bebop|bossa|jam session|trio|quartet|quintet|'
        r'sextet|octet|standards|crooner)\b',
        re.I,
    )

    _MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
    _DAY_RE = re.compile(
        r'^\s*(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s+'
        r'([A-Za-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?\s*:\s*(.+)$',
        re.I,
    )
    _HEADING_RE = re.compile(r'^\s*([A-Za-z]+)\s+(\d{4})\s*$')
    _TICKETS_RE = re.compile(r'\s*(?:limited free\s+)?tickets:?\s*https?://\S+', re.I)
    _ITEM_RE = re.compile(r'^(?P<title>.+?)\s+(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>[ap])m\b', re.I)

    def __init__(self):
        super().__init__('The Lighthouse Cafe')
        self.base_url = self.PAGE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of The Lighthouse Cafe...")
        html = self.fetch_page(self.PAGE_URL)
        if not html:
            self.log("Failed to fetch The Lighthouse Cafe home page")
            return []

        soup = self.parse_html(html)
        now = la_now()
        events: List[Event] = []
        seen = set()
        kept = dropped = 0
        year: Optional[int] = None
        heading_month = 0

        for el in soup.find_all(['h1', 'h2', 'h3', 'p']):
            text = self.clean_text(el.get_text(' ', strip=True))
            heading = self._HEADING_RE.match(text) if el.name != 'p' else None
            if heading and heading.group(1).lower() in self._MONTHS:
                year = int(heading.group(2))
                heading_month = self._MONTHS[heading.group(1).lower()]
                continue
            day = self._DAY_RE.match(text)
            if not day:
                continue
            date = self._resolve_date(day, year, heading_month)
            if not date:
                self.log(f"  - skipping line with an inconsistent date: {text[:60]}")
                continue

            for title, when in self._items(day.group(4), date):
                if not self.JAZZ_RE.search(title):
                    dropped += 1
                    continue
                kept += 1
                if when < now:
                    continue
                event = self.create_event(
                    title=title,
                    description=f'Live jazz at The Lighthouse Cafe, Hermosa Beach: {title}.',
                    venue_name=self.VENUE_NAME,
                    address=self.VENUE_ADDRESS,
                    event_date=when,
                    url=f'{self.PAGE_URL}#{when:%Y-%m-%dT%H:%M}',
                    category='Music',
                    latitude=self.VENUE_LAT,
                    longitude=self.VENUE_LNG,
                )
                if event and event.url not in seen:
                    seen.add(event.url)
                    events.append(event)

        self.log(f"Kept {kept} jazz item(s), dropped {dropped} non-jazz; "
                 f"{len(events)} upcoming event(s)")
        return events

    def _resolve_date(self, day, year: Optional[int], heading_month: int = 0):
        """The line's date, checked against its printed weekday.

        The year comes from the nearest month heading above the line. A line
        whose month is much earlier than that heading's ("January 1st" still
        under "December 2026") belongs to the following year.
        """
        weekday, month_name, day_s = day.group(1), day.group(2), day.group(3)
        month = self._MONTHS.get(month_name.lower())
        if not month:
            return None
        if year and heading_month - month >= 6:
            year += 1
        today = la_now().year
        for y in ([year] if year else [today, today + 1]):
            try:
                d = datetime(y, month, int(day_s))
            except ValueError:
                continue
            if calendar.day_name[d.weekday()].lower() == weekday.lower():
                return d
        return None

    def _items(self, rest: str, date: datetime):
        """Yield (title, start) for each '<act> <time>' item of a day's line."""
        for piece in self._TICKETS_RE.sub('', rest).split(','):
            m = self._ITEM_RE.match(self.clean_text(piece))
            if not m:
                continue  # e.g. "Christmas Eve - Closed": no time, no event
            hour = int(m.group('h')) % 12 + (12 if m.group('ap').lower() == 'p' else 0)
            when = date.replace(hour=hour, minute=int(m.group('m') or 0))
            if hour == 0:  # "12am" is the small hours after that day's evening
                when += timedelta(days=1)
            yield m.group('title').strip(), when
