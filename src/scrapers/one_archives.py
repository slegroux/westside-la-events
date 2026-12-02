"""
Scraper for ONE Archives at the USC Libraries (West Adams).
Source: https://one.usc.edu/events

Beyond the Westside. Drupal HTML: the "Upcoming Events" cards each have a link
and an `.event-card__datetimes` line, either a run ("On: Oct 23 2026 - Jan 23
2027", an exhibition: kept while on view, like the gallery shows) or a single
day with a time ("On: Dec 8 2026 at: 6:00 pm", a program). A single day with
no time is stored as a date only.
"""
import re
from datetime import date, datetime
from typing import List, Optional

from .artlogic import _MONTHS
from .base import BaseScraper
from .beyond_galleries import BeyondGalleryMixin, apply_clock
from src.data.models import Event

_DATE = r'(?P<{n}m>[A-Za-z]{{3,9}})\.?\s+(?P<{n}d>\d{{1,2}}),?\s+(?P<{n}y>\d{{4}})'
_WHEN_RE = re.compile(
    rf'On:\s*{_DATE.format(n="a")}(?:\s*[-–—]\s*{_DATE.format(n="b")})?(?:\s*at:?\s*(?P<time>.+))?$',
    re.I,
)


class OneArchivesScraper(BeyondGalleryMixin, BaseScraper):
    """Scraper for ONE Archives at the USC Libraries."""

    VENUE_NAME = 'ONE Archives at the USC Libraries'
    VENUE_ADDRESS = '909 W Adams Blvd, Los Angeles, CA 90007'
    VENUE_LAT = 34.031033
    VENUE_LNG = -118.2815568

    BASE_URL = 'https://one.usc.edu'
    EVENTS_URL = f'{BASE_URL}/events'

    def __init__(self):
        super().__init__('ONE Archives at USC')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of ONE Archives at USC...")
        html = self.fetch_page(self.EVENTS_URL)
        if not html:
            self.log("Failed to fetch the events page")
            return []
        cards = self.parse_html(html).select('article.card')
        if not cards:
            self.log("No event cards found")
            return []

        events: List[Event] = []
        seen = set()
        for card in cards:
            try:
                built = self._build_events(card)
            except Exception as e:
                self.log(f"  x error building a card: {e}")
                continue
            for event in built:
                if event.url not in seen:
                    seen.add(event.url)
                    events.append(event)
        self.log(f"Scraped {len(events)} event(s) from {len(cards)} card(s)")
        return events

    @staticmethod
    def _date(m: re.Match, n: str) -> Optional[date]:
        month = _MONTHS.get(m.group(f'{n}m')[:3].lower())
        if not month:
            return None
        try:
            return date(int(m.group(f'{n}y')), month, int(m.group(f'{n}d')))
        except ValueError:
            return None

    def _build_events(self, card) -> List[Event]:
        link = card.select_one('h2 a[href]')
        title = self.clean_text(link.get_text(' ')) if link else ''
        when_el = card.select_one('.event-card__datetimes')
        when_text = self.clean_text(when_el.get_text(' ')) if when_el else ''
        m = _WHEN_RE.match(when_text)
        start = self._date(m, 'a') if m else None
        if not (title and start):
            self.log(f"  - no parseable date ({when_text!r}), skipping: {title or '(untitled)'}")
            return []

        url = self.normalize_url(link['href'], self.BASE_URL)
        image = card.select_one('.card__media img')
        image_url = self.normalize_url(image['src'], self.BASE_URL) if image and image.get('src') else ''
        blurb = card.select_one('.body-text')
        description = (self.clean_text(blurb.get_text(' ')) if blurb else '') \
            or f'{title} at ONE Archives at the USC Libraries.'

        end = self._date(m, 'b') if m.group('bm') else None
        if end and end > start:
            return self.show_events(title, description, start, end, url, image_url)

        when, end_when, timed = apply_clock(
            datetime(start.year, start.month, start.day), m.group('time') or '')
        # A timed event is over once it has ended; a date-only one after its day.
        now = datetime.now()
        if (end_when or when) < (now if timed else datetime.combine(now.date(), datetime.min.time())):
            return []
        event = self.gallery_event(
            title=title, description=description, event_date=when, end_date=end_when,
            url=url, image_url=image_url)
        return [event] if event else []
