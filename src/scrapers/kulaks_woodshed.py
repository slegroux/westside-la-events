"""
Scraper for Kulak's Woodshed (North Hollywood music room).
Source: https://kulakswoodshed.com/calendar/

The calendar is one hand-edited WordPress page. Months are bold headings
("December 2026") and each day is a ``<br>``-separated block:

    Friday 12/4
    8 - 10pm
    Steven Wagner
    https://www.facebook.com/...

Days with nothing booked say "available", and tentative ones carry "(hold)";
neither is an event. Below the live months the same page keeps years of archive
in the same format, so an entry is only accepted when its resolved date falls
in the month of the heading it sits under (``yearless.py`` resolves the
year-less date and checks the weekday). Weekly open-mic nights are listed day
by day on the page, so they come through as ordinary entries.

Event URLs are the calendar page plus a ``#<iso-minute>`` fragment, since one
page covers every show. No prices are published.

This is outside the Westside box, so REGION opts it into the "beyond" tab.
"""
import re
from datetime import datetime
from typing import List, Optional, Tuple

from .base import BaseScraper
from .yearless import la_now, parse_time_range, parse_yearless_date
from src.data.models import Event

_MONTH_NUMBERS = {
    'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6,
    'july': 7, 'august': 8, 'september': 9, 'october': 10, 'november': 11,
    'december': 12,
}


class KulaksWoodshedScraper(BaseScraper):
    """Scraper for Kulak's Woodshed's calendar page."""

    REGION = 'beyond'

    BASE_URL = 'https://kulakswoodshed.com'
    LISTING_URL = 'https://kulakswoodshed.com/calendar/'

    VENUE_NAME = "Kulak's Woodshed"
    VENUE_ADDRESS = '5230 1/2 Laurel Canyon Blvd, North Hollywood, CA 91607'
    VENUE_LAT = 34.1815648
    VENUE_LNG = -118.3964523

    _HEADING_RE = re.compile(r'^([A-Za-z]+)\s+(20\d{2})$')
    _DAY_RE = re.compile(r'^[A-Za-z]+day\s+\d{1,2}/\d{1,2}\b')
    _NOISE_RE = re.compile(r'^(https?://\S+|[-–—]+|for more details.*)$', re.I)

    def __init__(self):
        super().__init__("Kulak's Woodshed")
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Kulak's Woodshed...")
        events: List[Event] = []

        html = self.fetch_page(self.LISTING_URL)
        if not html:
            self.log("Failed to fetch the Kulak's Woodshed calendar")
            return events

        now = la_now()
        heading: Optional[Tuple[int, int]] = None  # (year, month) of the last heading
        block: List[str] = []
        blocks: List[Tuple[Optional[Tuple[int, int]], List[str]]] = []

        for p in self.parse_html(html).select('p.wp-block-paragraph'):
            for br in p.find_all('br'):
                br.replace_with('\n')
            for line in p.get_text().split('\n'):
                line = self.clean_text(line)
                if not line:
                    continue
                m = self._HEADING_RE.match(line)
                if m and m.group(1).lower() in _MONTH_NUMBERS:
                    if block:
                        blocks.append((heading, block))
                    block = []
                    heading = (int(m.group(2)), _MONTH_NUMBERS[m.group(1).lower()])
                elif self._DAY_RE.match(line):
                    if block:
                        blocks.append((heading, block))
                    block = [line]
                elif block:
                    block.append(line)
        if block:
            blocks.append((heading, block))
        self.log(f"Found {len(blocks)} dated block(s)")

        seen = set()
        for block_heading, lines in blocks:
            try:
                event = self._parse_block(block_heading, lines, now)
            except Exception as e:  # one malformed entry must not lose the rest
                self.log(f"  - skipping '{lines[0] if lines else '?'}': {e}")
                continue
            if not event or event.url in seen:
                continue
            seen.add(event.url)
            events.append(event)
            self.log(f"  ✓ {event.event_date:%Y-%m-%d %H:%M} {event.title}")

        self.log(f"Scraped {len(events)} upcoming show(s)")
        return events

    def _parse_block(self, heading, lines: List[str], now: datetime) -> Optional[Event]:
        date_line, rest = lines[0], lines[1:]
        if not rest or rest[0].lower() in ('available', '(hold)') or any(l.lower() == '(hold)' for l in rest[:2]):
            return None  # nothing booked, or only tentatively

        day = parse_yearless_date(date_line)
        if not day:
            self.log(f"  - skipping '{date_line}': date not usable (past, too far ahead or weekday mismatch)")
            return None
        if heading and (day.year, day.month) != heading:
            self.log(f"  - skipping '{date_line}': not in its heading's month (archive)")
            return None

        parsed = parse_time_range(rest[0], default_pm=True)
        if not parsed:
            self.log(f"  - skipping '{date_line}': no time listed")
            return None
        start, end = parsed
        when = datetime.combine(day, start)
        if when < now:
            return None

        text = [l for l in rest[1:] if not self._NOISE_RE.match(l)]
        if not text:
            return None
        title = text[0]
        details = text[1:]
        if title.endswith(':') and details:
            title = f"{title} {details[0]}"
            details = details[1:]

        return self.create_event(
            title=title,
            description='. '.join(details),
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=when,
            end_date=datetime.combine(day, end) if end else None,
            url=f"{self.LISTING_URL}#{when:%Y-%m-%dT%H:%M}",
            category='Music',
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )
