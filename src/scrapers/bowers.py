"""
Scraper for the Bowers Museum (Santa Ana).
Source: https://www.bowers.org/index.php/programs and .../exhibitions

Beyond the Westside, just over the Orange County line: listed on purpose, as
one of the region's larger museums. The programs pages are server HTML, one
`.eb-event-container` per event with a "01.09.2027 1:30 pm - 3:30 pm" line, ten
to a page (`?start=10`). Exhibitions come from the current/upcoming pages; a
show marked only "Now Open" has no dates and is left out.
"""
import re
from datetime import datetime
from typing import List, Optional

from .museum_common import MuseumScraper, parse_times
from .museum_exhibitions import Exhibitions, with_exhibitions
from src.data.models import Event

_VENUE = ('Bowers Museum', '2002 N Main St, Santa Ana, CA 92706', 33.7631, -117.8678)
_BASE = 'https://www.bowers.org/index.php'


@with_exhibitions(Exhibitions(
    urls=(f'{_BASE}/exhibitions/current-exhibitions', f'{_BASE}/exhibitions/upcoming-exhibitions'),
    card='.article-carousel-pro-text, div:has(> .article-body)',  # featured, then the rest
    title='h2', link='h2 a[href]', date='.field-value',
    description='.article-introtext', venue=_VENUE,
))
class BowersScraper(MuseumScraper):
    REGION = 'beyond'
    PROGRAMS_URL = f'{_BASE}/programs'
    MAX_PAGES = 6

    VENUE_NAME, VENUE_ADDRESS, VENUE_LAT, VENUE_LNG = _VENUE

    def __init__(self):
        super().__init__('Bowers Museum')
        self.base_url = 'https://www.bowers.org'

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of the Bowers Museum...")
        self._start_budget()
        events, seen = [], set()
        for page in range(self.MAX_PAGES):
            if self._over_budget():
                break
            html = self.fetch_page(f'{self.PROGRAMS_URL}?start={page * 10}' if page else self.PROGRAMS_URL)
            cards = self.parse_html(html).select('.eb-event-container') if html else []
            fresh = False
            for card in cards:
                event = self._parse_card(card)
                if event and (event.url, event.event_date) not in seen:
                    seen.add((event.url, event.event_date))
                    events.append(event)
                    fresh = True
            if not fresh:
                break
        self.log(f"Scraped {len(events)} program(s)")
        return events

    def _parse_card(self, card) -> Optional[Event]:
        def text(selector):
            node = card.select_one(selector)
            return self.clean_text(node.get_text(' ')) if node else ''

        link = card.select_one('a.eb-event-title[href]')
        when = text('.eb-event-date-info')
        day = re.search(r'\b(\d{2}\.\d{2}\.\d{4})\b', when)
        if not (link and day) or text('.eb-event-location-info') not in ('', self.VENUE_NAME):
            return None
        date = datetime.strptime(day.group(1), '%m.%d.%Y').date()
        start_clock, end_clock = parse_times(when)
        start = self.combine(date, start_clock)
        if not self.is_upcoming(start, None, has_time=start_clock is not None):
            return None
        image = card.select_one('img[src]')
        return self.make_event(
            title=text('a.eb-event-title'), start=start,
            url=self.normalize_url(link['href'], self.base_url),
            end=self.combine(date, end_clock) if end_clock else None,
            description=text('.eb-description-details'),
            image_url=self.normalize_url(image['src'], self.base_url).replace(' ', '%20') if image else '')
