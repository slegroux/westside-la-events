"""
Scraper for live jazz in the Grand Lobby of The Culver Hotel.
Source: https://www.culverhotel.com/culver-city-california-events

The events page states the lobby's standing hours in a "Jazz Nights" block:

    TUESDAY-THURSDAY | 7PM-10PM | FRIDAY-SATURDAY | 8PM-11PM | SATURDAY-SUNDAY | 1PM-4PM

The nightly lineup is only published as a PDF, which is deliberately not read.
Each stated slot is expanded over the next 2 weeks. Nothing is generated when
the block is missing, so a page redesign yields no events instead of stale ones.
"""
import re
from datetime import datetime
from typing import List, Set, Tuple

from .base import BaseScraper
from .weekly import WEEKDAYS, parse_clock, weekly_occurrences
from src.data.models import Event

_DAY = '|'.join(WEEKDAYS)
# "TUESDAY-THURSDAY | 7PM-10PM": a weekday (range) followed by its hours (the
# page text carries a literal "|" between the two).
_SLOT_RE = re.compile(
    rf'\b(?P<first>{_DAY})(?:\s*[-–]\s*(?P<last>{_DAY}))?[\s|]+'
    r'(?P<start>\d{1,2}(?::\d{2})?\s*[ap]m)\s*[-–]\s*(?P<end>\d{1,2}(?::\d{2})?\s*[ap]m)',
    re.I,
)


class CulverHotelJazzScraper(BaseScraper):
    """Standing Grand Lobby jazz hours at The Culver Hotel."""

    VENUE_NAME = 'The Culver Hotel'
    VENUE_ADDRESS = '9400 Culver Blvd, Culver City, CA 90232'
    VENUE_LAT = 34.0237827
    VENUE_LNG = -118.3942011

    # Two weeks: the hotel names no performers, so a longer window only adds
    # identical cards. The scrape runs daily, so the window rolls forward.
    WEEKS = 2
    MAX_HEADING_GAP = 300  # characters between the heading and its first hours line

    def __init__(self):
        super().__init__('Culver Hotel Jazz')
        self.base_url = 'https://www.culverhotel.com'
        self.events_url = f'{self.base_url}/culver-city-california-events'

    def scrape(self) -> List[Event]:
        self.log('Starting scrape...')
        try:
            html = self.fetch_page(self.events_url)
            if not html:
                self.log('Failed to fetch events page')
                return []

            slots = self._slots(self.parse_html(html).get_text(' ', strip=True))
            if not slots:
                self.log('No "Jazz Nights" hours found on page; no events')
                return []

            events = []
            seen: Set[datetime] = set()
            for weekdays, start, end in slots:
                for moment in weekly_occurrences(weekdays, start, self.WEEKS):
                    if moment in seen:
                        continue
                    seen.add(moment)
                    event = self._event(moment, end)
                    if event:
                        events.append(event)
            events.sort(key=lambda e: e.event_date)
            self.log(f'Generated {len(events)} Grand Lobby jazz sessions from {len(slots)} stated slots')
            return events
        except Exception as e:
            self.log(f'Error during scrape: {e}')
            return []

    def _slots(self, text: str) -> List[Tuple[List[int], tuple, tuple]]:
        """(weekdays, start clock, end clock) for each hours line in the Jazz Nights block."""
        text = ' '.join(text.split())
        # "Jazz Nights" also appears in the site menu, so try each occurrence.
        for heading in re.finditer(r'Jazz Nights', text, re.I):
            block = text[heading.end():]
            # The block ends at its "Schedule" / "Reserve a table" buttons.
            stop = re.search(r'\bSchedule\b|Reserve a table', block, re.I)
            if stop:
                block = block[:stop.start()]

            # The hours follow the heading directly; a later mention of "jazz
            # nights" (the FAQ) must not lend it unrelated opening hours.
            first = _SLOT_RE.search(block)
            if not first or first.start() > self.MAX_HEADING_GAP:
                continue

            slots = []
            for match in _SLOT_RE.finditer(block):
                first = WEEKDAYS[match.group('first').lower()]
                last = WEEKDAYS[(match.group('last') or match.group('first')).lower()]
                span = (last - first) % 7
                weekdays = [(first + i) % 7 for i in range(span + 1)]
                start, end = parse_clock(match.group('start')), parse_clock(match.group('end'))
                if start and end:
                    slots.append((weekdays, start, end))
            if slots:
                return slots
        return []

    def _event(self, moment: datetime, end: tuple):
        finish = moment.replace(hour=end[0], minute=end[1])
        return self.create_event(
            title='Live Jazz in the Grand Lobby',
            description=('Live jazz, piano bar classics and vinyl DJ sets in the Grand Lobby of '
                         'The Culver Hotel, with modern California fare and classic cocktails.'),
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=moment,
            end_date=finish if finish > moment else None,
            url=f"{self.events_url}#{moment:%Y-%m-%dT%H:%M}",
            category='Music',
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )
