"""
Scraper for the GRAMMY Museum (L.A. Live, downtown LA).
Source: https://www.grammymuseum.org/programs/

WordPress server HTML: each ``.eventListItem`` has a date line such as
"December 04, 2026 (07:30 PM - 09:00 PM PT)", a title link and a location label.
The list mixes the L.A. museum with the New York one ("N.Y.C.", time zone ET)
and virtual rows, so only rows located "L.A." are kept. A "Sold Out" badge is
recorded as price_note "Sold out".

The museum is downtown, outside the Westside box, so REGION puts it in the beyond tab.
"""
import re
from typing import List

from .museum_common import MuseumScraper, parse_dates, parse_times
from .museum_exhibitions import Exhibitions, with_exhibitions
from src.data.models import Event


@with_exhibitions(Exhibitions(
    urls=('https://grammymuseum.org/exhibits/',),
    card='.lpli_content', title='h2', date='.exhibitDate', description='p',
    venue=('GRAMMY Museum', '800 W Olympic Blvd, Los Angeles, CA 90015', 34.0447, -118.2646),
))
class GrammyMuseumScraper(MuseumScraper):
    """Scraper for GRAMMY Museum programs."""

    REGION = 'beyond'

    BASE_URL = 'https://www.grammymuseum.org'
    EVENTS_URL = 'https://www.grammymuseum.org/programs/'

    VENUE_NAME = 'GRAMMY Museum'
    VENUE_ADDRESS = '800 W Olympic Blvd, Los Angeles, CA 90015'
    VENUE_LAT = 34.0447
    VENUE_LNG = -118.2646

    def __init__(self):
        super().__init__('GRAMMY Museum')

    def scrape(self) -> List[Event]:
        self.log("Starting GRAMMY Museum scrape...")
        self._start_budget()
        html = self.fetch_page(self.EVENTS_URL, retry=2)
        if not html:
            self.log("Failed to fetch the GRAMMY Museum programs page")
            return []

        items = self.parse_html(html).select('.eventListItem')
        events: List[Event] = []
        seen = set()
        dropped = {'not_la': 0, 'past': 0, 'undated': 0}
        for item in items:
            event = self._parse_item(item, dropped)
            if event and event.url not in seen:
                seen.add(event.url)
                events.append(event)

        self.log(f"{len(items)} row(s): kept {len(events)}, dropped {dropped}")
        return events

    def _parse_item(self, item, dropped: dict):
        link = item.select_one('.eventTitle a')
        title = self.clean_text(link.get_text(' ')) if link else ''
        if not title:
            return None

        location_el = item.select_one('.eventLocation')
        location = self.clean_text(location_el.get_text(' ')) if location_el else ''
        if not re.fullmatch(r'L\.?A\.?', location, re.I):
            dropped['not_la'] += 1
            return None

        date_el = item.select_one('.eventDate')
        date_text = self.clean_text(date_el.get_text(' ')) if date_el else ''
        dates = parse_dates(date_text)
        if not dates:
            dropped['undated'] += 1
            self.log(f"Skipping '{title}': no parseable date {date_text!r}")
            return None
        clock, end_clock = parse_times(date_text.split('(', 1)[1] if '(' in date_text else '')
        start = self.combine(dates[0], clock)
        end = self.combine(dates[0], end_clock) if clock and end_clock else None
        if not self.is_upcoming(start, has_time=clock is not None):
            dropped['past'] += 1
            return None

        # The museum programs only music (interviews, listening sessions, a
        # sensory-friendly day), which the title classifier files under Art.
        extra = {'category': 'Music'}
        if item.select_one('.eventImgSoldOutContainer'):
            extra.update(price=None, price_note='Sold out')
        style = (item.select_one('.eventImg') or {}).get('style', '')
        image = re.search(r'url\(([^)]+)\)', style)
        return self.make_event(
            title=title,
            start=start,
            end=end,
            url=self.normalize_url(link['href'], self.BASE_URL),
            image_url=image.group(1).strip('\'"') if image else '',
            **extra,
        )
