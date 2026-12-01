"""
Scraper for Jazz at Naz / Jazz Club at The Soraya (CSUN, Northridge).
Source: https://thesoraya.org/en/jazz-at-naz/

This is a "beyond the Westside" source: 18111 Nordhoff St is outside the
coverage box, so REGION opts it into the separate tab and its events are
validated against LA County instead.

The series page is server-rendered. Each ``c-event-card`` holds a title (parts
separated by ``<br>``, an italic "Jazz Club" tag on dinner-club shows), a
More Info link, and one date line per performance:

    Wed Feb 17 | 8PM<br>Thu Feb 18 | 8PM

Dates carry a weekday but no year. The year is the next one on or after
yesterday in which that month/day exists; the printed weekday must then match,
otherwise the date is skipped and logged rather than guessed. One card can list
several performances, so each occurrence gets a ``#YYYY-MM-DDTHH:MM`` URL
fragment: consecutive nights, and a matinee plus an evening show on one day,
must not collapse into one event on insert.
"""
import re
from datetime import date, datetime, timedelta
from typing import List, Optional

from .base import BaseScraper
from .weekly import la_now
from src.data.models import Event


WEEKDAY_ABBR = {'mon': 0, 'tue': 1, 'wed': 2, 'thu': 3, 'fri': 4, 'sat': 5, 'sun': 6}
MONTH_ABBR = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
    'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12,
}


class SorayaJazzScraper(BaseScraper):
    """Scraper for the Jazz at Naz series page at The Soraya."""

    REGION = 'beyond'

    LISTING_URL = 'https://thesoraya.org/en/jazz-at-naz/'

    VENUE_NAME = 'The Soraya'
    VENUE_ADDRESS = '18111 Nordhoff St, Northridge, CA 91330'
    VENUE_LAT = 34.2455346
    VENUE_LNG = -118.5263221

    # "Wed Feb 17 | 8PM" / "Sun Feb 21 | 2PM" / "Fri Mar 5 | 7:30PM"
    _DATE_RE = re.compile(
        r'\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\.?\s+'
        r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})'
        r'\s*\|\s*(\d{1,2})(?::(\d{2}))?\s*([AP]M)',
        re.I,
    )
    _SRCSET_640_RE = re.compile(r'(\S+)\s+640w')

    def __init__(self):
        super().__init__('Jazz at The Soraya')

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Jazz at The Soraya...")
        events: List[Event] = []

        html = self.fetch_page(self.LISTING_URL)
        if not html:
            self.log("Failed to fetch the Jazz at Naz page")
            return events

        soup = self.parse_html(html)
        cards = soup.select('.c-event-card')
        self.log(f"Found {len(cards)} event card(s)")
        if not cards:
            self.log("No event cards on the page; returning no events")
            return events

        now = la_now()
        today = now.date()
        seen = set()
        skipped = 0
        for card in cards:
            try:
                parsed, bad = self._parse_card(card, now, today)
            except Exception as e:
                self.log(f"  ✗ error parsing card: {e}")
                continue
            skipped += bad
            for event in parsed:
                if event.url in seen:
                    continue
                seen.add(event.url)
                events.append(event)
                self.log(f"  ✓ {event.event_date:%Y-%m-%d %H:%M} {event.title}")

        if skipped:
            self.log(f"Skipped {skipped} date(s) whose weekday did not match the inferred year")
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _parse_card(self, card, now: datetime, today: date):
        """Return (events, skipped_date_count) for one event card."""
        title_el = card.select_one('.c-event-card__title')
        if not title_el:
            return [], 0
        # An italic "Jazz Club" tag marks the dinner-club shows; it is a label,
        # not part of the title.
        is_club = False
        for tag in title_el.find_all('i'):
            if tag.get_text(strip=True).lower() == 'jazz club':
                is_club = True
                tag.decompose()
        parts = [self.clean_text(p) for p in title_el.get_text('\n', strip=True).split('\n')]
        title = ' - '.join(p for p in parts if p)
        if not title:
            return [], 0

        link = card.select_one('a.c-btn--secondary[href]') or card.select_one('a.c-event-card__permalink[href]')
        link_url = link['href'].strip() if link else self.LISTING_URL

        description = (
            'Jazz Club at The Soraya, CSUN.' if is_club else 'Jazz at Naz at The Soraya, CSUN.'
        )

        date_el = card.select_one('.c-event-card__daterange')
        if not date_el:
            return [], 0
        date_text = date_el.get_text('\n', strip=True)

        image_url = self._image_url(card)
        events: List[Event] = []
        skipped = 0
        for m in self._DATE_RE.finditer(date_text):
            start = self._resolve(m, today)
            if start is None:
                skipped += 1
                self.log(f"  ! skipping '{title}' {m.group(0)!r}: weekday does not match inferred year")
                continue
            if start < now:
                continue
            event = self.create_event(
                title=title,
                description=description,
                venue_name=self.VENUE_NAME,
                address=self.VENUE_ADDRESS,
                event_date=start,
                url=f"{link_url.split('#')[0]}#{start:%Y-%m-%dT%H:%M}",
                image_url=image_url,
                category='Music',
                latitude=self.VENUE_LAT,
                longitude=self.VENUE_LNG,
            )
            if event:
                events.append(event)
        return events, skipped

    @staticmethod
    def _resolve(m, today: date) -> Optional[datetime]:
        """Infer the year of a "Thu Feb 11 | 8PM" stamp, validating the weekday."""
        weekday = WEEKDAY_ABBR[m.group(1).lower()[:3]]
        month = MONTH_ABBR[m.group(2).lower()[:3]]
        day = int(m.group(3))
        hour = int(m.group(4)) % 12 + (12 if m.group(6).upper() == 'PM' else 0)
        minute = int(m.group(5) or 0)
        cutoff = today - timedelta(days=1)
        for year in (cutoff.year, cutoff.year + 1):
            try:
                d = date(year, month, day)
            except ValueError:
                continue
            if d >= cutoff:
                if d.weekday() != weekday:
                    return None
                return datetime(year, month, day, hour, minute)
        return None

    def _image_url(self, card) -> str:
        img = card.select_one('img')
        if not img:
            return ''
        srcset = img.get('data-srcset', '')
        m = self._SRCSET_640_RE.search(srcset)
        if m:
            return m.group(1)
        return (img.get('src') or '').strip()
