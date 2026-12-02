"""
Scraper for LA Plaza de Cultura y Artes (El Pueblo, downtown LA).
Source: https://www.lapca.org/upcoming-programs/

WordPress server HTML: each ``li.event-list-item`` has a title that ends in a
price or status after a pipe ("... | $45", "... | SOLD OUT", "... | Free with
RSVP"), a venue line (the museum or its LA Cocina de Gloria Molina kitchen), a
date and a time. Cooking classes at the kitchen are at the same address, so the
venue name is kept and the address is fixed.

LA Plaza is downtown, outside the Westside box, so REGION puts it in the beyond tab.
"""
import re
from typing import List

from .museum_common import MuseumScraper, parse_dates, parse_times
from src.data.models import Event


class LAPlazaScraper(MuseumScraper):
    """Scraper for LA Plaza de Cultura y Artes programs."""

    REGION = 'beyond'

    BASE_URL = 'https://lapca.org'
    EVENTS_URL = 'https://www.lapca.org/upcoming-programs/'

    VENUE_NAME = 'LA Plaza de Cultura y Artes'
    VENUE_ADDRESS = '501 N Main St, Los Angeles, CA 90012'
    VENUE_LAT = 34.0564
    VENUE_LNG = -118.2397

    def __init__(self):
        super().__init__('LA Plaza de Cultura y Artes')

    def scrape(self) -> List[Event]:
        self.log("Starting LA Plaza scrape...")
        self._start_budget()
        html = self.fetch_page(self.EVENTS_URL, retry=2)
        if not html:
            self.log("Failed to fetch the LA Plaza programs page")
            return []

        items = self.parse_html(html).select('li.event-list-item')
        events: List[Event] = []
        seen = set()
        dropped = {'past': 0, 'undated': 0}
        for item in items:
            event = self._parse_item(item, dropped)
            if event and event.url not in seen:
                seen.add(event.url)
                events.append(event)

        self.log(f"{len(items)} row(s): kept {len(events)}, dropped {dropped}")
        return events

    def _parse_item(self, item, dropped: dict):
        link = item.select_one('h3 a')
        raw_title = self.clean_text(link.get_text(' ')) if link else ''
        if not raw_title:
            return None
        title, _, status = raw_title.rpartition(' | ')
        if not title:
            title, status = raw_title, ''

        meta = [self.clean_text(d.get_text(' ')) for d in item.select('.meta-data > div')]
        dates = next((parse_dates(m) for m in meta if parse_dates(m)), None)
        if not dates:
            dropped['undated'] += 1
            self.log(f"Skipping '{title}': no parseable date {meta!r}")
            return None
        clock = next((c for c, _ in (parse_times(m) for m in meta) if c), None)
        start = self.combine(dates[0], clock)
        end = self.combine(dates[1], None) if dates[1] else None
        if not self.is_upcoming(start, end, has_time=clock is not None):
            dropped['past'] += 1
            return None

        excerpt = item.select_one('.event-excerpt')
        venue = meta[0] if meta else ''
        price_fields = self._price(status)
        img = item.select_one('img.wp-post-image')
        image_src = (img.get('data-src') or img.get('src') or '') if img else ''
        return self.make_event(
            title=title,
            start=start,
            end=end,
            url=link['href'],
            description=self.clean_text(excerpt.get_text(' ')) if excerpt else '',
            image_url=image_src if image_src.startswith('http') else '',
            **price_fields,
        )

    @staticmethod
    def _price(status: str) -> dict:
        """create_event price fields from the title's trailing status."""
        low = status.lower()
        if 'sold out' in low:
            return {'price': None, 'price_note': 'Sold out'}
        if low.startswith('free'):
            return {'is_free': True}
        m = re.fullmatch(r'\$(\d+(?:\.\d{2})?)', status.strip())
        if m:
            return {'price': float(m.group(1))}
        return {}
