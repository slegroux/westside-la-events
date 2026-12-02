"""
Scraper for the Armory Center for the Arts (Pasadena).
Source: https://armoryarts.org/calendar/events

Beyond the Westside. The listing is HTML (`.item-block` cards with a
`<time datetime>` date, title, blurb and image) and also includes years of past
events, so only cards dated today or later are kept. Each kept event's own page
carries a schema.org Event in JSON-LD with the start and end time
("Dec 12, 2026T11:00") and the price; a card whose page can't be read still
becomes a date-only event.
"""
import json
import re
from datetime import datetime
from typing import List, Optional

from .artlogic import _MONTHS
from .base import BaseScraper
from .beyond_galleries import BeyondGalleryMixin
from src.data.models import Event

# "Dec 12, 2026T11:00" (not ISO: the site writes the month as a name)
_LD_DATE_RE = re.compile(r'([A-Za-z]{3,9})\.? (\d{1,2}), (\d{4})T(\d{1,2}):(\d{2})')
_LD_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)


class ArmoryArtsScraper(BeyondGalleryMixin, BaseScraper):
    """Scraper for the Armory Center for the Arts calendar."""

    VENUE_NAME = 'Armory Center for the Arts'
    VENUE_ADDRESS = '145 N Raymond Ave, Pasadena, CA 91103'
    VENUE_LAT = 34.1483692
    VENUE_LNG = -118.1493848

    BASE_URL = 'https://armoryarts.org'
    LISTING_URL = f'{BASE_URL}/calendar/events'

    # Upcoming events only, so this is a safety rail, not a typical count.
    MAX_DETAIL_FETCHES = 25

    def __init__(self):
        super().__init__('Armory Center for the Arts')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Armory Center for the Arts...")
        html = self.fetch_page(self.LISTING_URL)
        if not html:
            self.log("Failed to fetch the events listing")
            return []
        soup = self.parse_html(html)

        today = datetime.now().date()
        cards = []
        for block in soup.select('.item-block'):
            time_el = block.select_one('time[datetime]')
            link = block.select_one('.title a[href]')
            if not (time_el and link):
                continue
            try:
                day = datetime.strptime(time_el['datetime'], '%Y-%m-%d').date()
            except ValueError:
                self.log(f"  - unreadable date {time_el['datetime']!r}, skipping")
                continue
            if day < today:
                continue
            blurb = block.select_one('.inner p')
            image = block.select_one('.img-holder img')
            cards.append({
                'day': day,
                'title': self.clean_text(link.get_text(' ')),
                'url': self.normalize_url(link['href'], self.BASE_URL),
                'blurb': self.clean_text(blurb.get_text(' ')) if blurb else '',
                'image': self.normalize_url(image['src'], self.BASE_URL) if image and image.get('src') else '',
            })
        if not cards:
            self.log("No upcoming events found")
            return []

        cards = cards[:self.MAX_DETAIL_FETCHES]
        self.prefetch_pages([c['url'] for c in cards])
        events: List[Event] = []
        seen = set()
        for card in cards:
            try:
                event = self._build_event(card)
            except Exception as e:
                self.log(f"  x error building '{card['title']}': {e}")
                continue
            if event and event.url not in seen:
                seen.add(event.url)
                events.append(event)
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _detail(self, url: str) -> dict:
        """The event page's JSON-LD Event, or {}."""
        html = self.fetch_page(url, retry=1)
        for raw in _LD_RE.findall(html or ''):
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            if isinstance(data, dict) and data.get('@type') == 'Event':
                return data
        return {}

    @staticmethod
    def _ld_datetime(text) -> Optional[datetime]:
        m = _LD_DATE_RE.match(text or '')
        month = _MONTHS.get(m.group(1)[:3].lower()) if m else None
        if not month:
            return None
        return datetime(int(m.group(3)), month, int(m.group(2)), int(m.group(4)), int(m.group(5)))

    def _build_event(self, card: dict) -> Optional[Event]:
        detail = self._detail(card['url'])
        start = self._ld_datetime(detail.get('startDate'))
        end = self._ld_datetime(detail.get('endDate'))
        if not start:
            self.log(f"  - no start time on the event page, using the listed date: {card['title']}")
            start = datetime(card['day'].year, card['day'].month, card['day'].day)
        if end is not None and end <= start:
            end = None

        # An Armory event with a price of 0 is free; no price stated stays unknown.
        is_free, price = False, None
        try:
            amount = float((detail.get('offers') or {}).get('price'))
            is_free, price = amount == 0, (amount or None)
        except (TypeError, ValueError):
            pass

        return self.gallery_event(
            title=card['title'],
            description=self.clean_text(detail.get('description')) or card['blurb'],
            event_date=start,
            end_date=end,
            url=card['url'],
            image_url=card['image'],
            price=price,
            is_free=is_free,
        )
