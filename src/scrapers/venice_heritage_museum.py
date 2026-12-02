"""
Scraper for the Venice Heritage Museum (Venice).
Source: https://veniceheritagemuseum.org/events

The events page is a Squarespace *page* of free-text blocks, not an events
collection. Under an "UPCOMING EVENTS" heading each event is a block of

    <h3>reception for new EXHibitions</h3>
    <p>Saturday, December 12, 3:00 pm-5:00 pm</p>
    <p>Admission is free</p>
    <p>description ...</p>

and everything after the "PAST EVENTS" heading is history (and has years). Dates
carry no year, so ``yearless.py`` supplies the rule: next occurrence on or after
yesterday, rejected beyond ~10 months or when the printed weekday disagrees.
Only a block whose second or third paragraph *starts* with a weekday and a date
counts as an event; the "EVENT INFORMATION" prose blocks are ignored.

All events share the page URL, so each gets a ``#<iso-minute>`` fragment.
"""
import re
import string
from datetime import datetime
from typing import List, Optional

from bs4 import Tag

from .base import BaseScraper
from .yearless import parse_time_range, parse_yearless_date
from src.data.models import Event

_DATE_LINE_RE = re.compile(
    r'^\s*(?:Mon|Tues?|Wed(?:nes)?|Thu(?:rs?)?|Fri|Sat(?:ur)?|Sun)[a-z]*\.?,?\s+[A-Za-z]+\.?\s+\d{1,2}', re.I)
_TIME_START_RE = re.compile(r'\d{1,2}(?::\d{2})?\s*[ap]\.?m', re.I)
_FREE_RE = re.compile(r'admission is free|free admission', re.I)


class VeniceHeritageMuseumScraper(BaseScraper):
    """Scraper for Venice Heritage Museum events."""

    BASE_URL = 'https://veniceheritagemuseum.org'
    EVENTS_URL = 'https://veniceheritagemuseum.org/events'
    VENUE_NAME = 'Venice Heritage Museum'
    VENUE_ADDRESS = '1234 Pacific Ave, Venice, CA 90291'
    VENUE_LAT = 33.9898638
    VENUE_LNG = -118.473863

    def __init__(self):
        super().__init__('Venice Heritage Museum')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape...")
        html = self.fetch_page(self.EVENTS_URL)
        if not html:
            self.log("Failed to fetch the events page")
            return []

        events: List[Event] = []
        in_upcoming = False
        for block in self.parse_html(html).select('.sqs-html-content'):
            heading = self.clean_text(block.get_text(' ')).upper()
            if heading == 'UPCOMING EVENTS':
                in_upcoming = True
                continue
            if heading == 'PAST EVENTS':
                break
            if not in_upcoming:
                continue
            event = self._parse_block(block)
            if event:
                events.append(event)

        if not events:
            self.log("No upcoming events listed")
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _parse_block(self, block: Tag) -> Optional[Event]:
        title_el = block.find(['h2', 'h3', 'h4'])
        paragraphs = [self.clean_text(p.get_text(' ')) for p in block.find_all('p')]
        paragraphs = [p for p in paragraphs if p]
        if not title_el or not paragraphs:
            return None
        title = self.clean_text(title_el.get_text(' '))
        # The site uppercases titles in CSS, so the markup's casing is careless
        # ("reception for new EXHibitions"): normalise anything not plainly cased.
        if title.isupper() or re.search(r'^[a-z]|[a-z][A-Z]', title):
            title = string.capwords(title.lower())

        date_line = next((p for p in paragraphs[:3] if _DATE_LINE_RE.match(p)), None)
        if not date_line:
            return None
        day = parse_yearless_date(date_line)
        if not day:
            self.log(f"  - date not usable ({date_line!r}), skipping: {title}")
            return None

        start = end = None
        t = _TIME_START_RE.search(date_line)
        times = parse_time_range(date_line[t.start():], default_pm=False) if t else None
        if times:
            start, end = times
        event_date = datetime.combine(day, start) if start else datetime.combine(day, datetime.min.time())
        end_date = datetime.combine(day, end) if end else None

        rest = [p for p in paragraphs if p != date_line and not _FREE_RE.fullmatch(p)]
        is_free = any(_FREE_RE.search(p) for p in paragraphs[:4])
        return self.create_event(
            title=title,
            description=' '.join(rest),
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=event_date,
            end_date=end_date,
            url=f'{self.EVENTS_URL}#{event_date:%Y-%m-%dT%H:%M}',
            is_free=is_free,
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )
