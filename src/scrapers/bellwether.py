"""
Scraper for The Bellwether (Westlake / west of downtown LA music venue).
Source: https://thebellwetherla.com/

A "beyond the Westside" source: 333 S Boylston St is outside the coverage box,
so REGION opts it into the separate tab and its events are validated against LA
County instead.

The home page is WordPress and server-renders the whole upcoming list inside
``.upcoming-events-list``, one ``div.detail-information`` per show, with
schema.org microdata: ``itemprop="name"`` on the title and
``itemprop="startDate" content="December 3, 2026 8:00pm"`` (the show time).
A "Doors: 7:00 pm | Show: 8:00 pm" line, a headline tag ("An Evening With"), a
support act and a Sold Out button are optional. The featured carousel above the
list repeats some shows, so only the list is read. Prices are not published.
"""
import re
from datetime import datetime
from typing import List, Optional

from .base import BaseScraper
from .weekly import la_now
from src.data.models import Event


class BellwetherScraper(BaseScraper):
    """Scraper for The Bellwether's upcoming-shows list."""

    REGION = 'beyond'

    SOURCE_NAME = 'The Bellwether'
    HOME_URL = 'https://thebellwetherla.com/'
    VENUE_NAME = 'The Bellwether'
    VENUE_ADDRESS = '333 S Boylston St, Los Angeles, CA 90017'
    VENUE_LAT = 34.0562378
    VENUE_LNG = -118.2584445

    # "December 3, 2026 8:00pm"
    _START_RE = re.compile(r'^([A-Za-z]+ \d{1,2}, \d{4}) (\d{1,2}:\d{2}) ?([ap]m)$', re.I)
    _MOVED_RE = re.compile(r'show moved to\s+(?:the\s+)?([^!.\n]+)', re.IGNORECASE)
    _DOORS_RE = re.compile(r'Doors:\s*(\d{1,2}:\d{2}\s*[ap]m)', re.I)

    def __init__(self):
        super().__init__(self.SOURCE_NAME)
        self.base_url = self.HOME_URL

    def scrape(self) -> List[Event]:
        self.log(f"Starting scrape of {self.SOURCE_NAME}...")
        page = self.fetch_page(self.HOME_URL)
        if not page:
            self.log("Failed to fetch The Bellwether home page")
            return []

        cards = self.parse_html(page).select('.upcoming-events-list div.detail-information')
        if not cards:
            self.log("No show cards found; returning no events")
            return []

        now = la_now()
        events: List[Event] = []
        seen = set()
        for card in cards:
            try:
                event = self._parse_card(card)
            except Exception as e:
                self.log(f"  x error parsing a show: {e}")
                continue
            if not event:
                continue
            if event.event_date < now:
                continue
            if event.url in seen:
                # One page for several dates ("Two Shows!"): keep each distinct.
                event.url = f"{event.url}#{event.event_date:%Y-%m-%dT%H:%M}"
            seen.add(event.url)
            events.append(event)

        self.log(f"Scraped {len(events)} upcoming event(s) from {len(cards)} card(s)")
        return events

    def _parse_card(self, card) -> Optional[Event]:
        title_el = card.select_one('[itemprop="name"]')
        title = self.clean_text(title_el.get_text(' ', strip=True)) if title_el else ''
        if not title:
            return None

        start_el = card.select_one('[itemprop="startDate"]')
        start = self._parse_start((start_el.get('content') if start_el else '') or '')
        if not start:
            self.log(f"  - skipping undated show '{title}'")
            return None

        moved = self._MOVED_RE.search(card.get_text(' ', strip=True))
        if moved and 'camille' not in moved.group(1).lower():
            # Listed here but played elsewhere (that venue lists it itself);
            # Camille's is a room in the same building, so those stay.
            self.log(f"  - skipping '{title}': show moved to {moved.group(1).strip()}")
            return None

        parts = []
        topline = card.select_one('.topline')
        if topline:
            parts.append(self._sentence(topline.get_text(' ', strip=True)))
        support = card.select_one('.support')
        if support:
            acts = re.sub(r'^(?:with|w/)\s+', '', self.clean_text(support.get_text(' ', strip=True)), flags=re.IGNORECASE)
            parts.append(f"With {acts}.")
        time_el = card.select_one('.time-show')
        doors = self._DOORS_RE.search(time_el.get_text(' ', strip=True)) if time_el else None
        if doors:
            parts.append(f"Doors {doors.group(1).lower()}.")

        link = card.find('a', href=True)
        url = link['href'].strip() if link else self.HOME_URL
        image = card.select_one('img')

        sold_out = card.select_one('a.soldout') is not None
        return self.create_event(
            title=title,
            description=' '.join(p for p in parts if p),
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            url=url,
            image_url=(image.get('src') or '').strip() if image else '',
            category='Music',
            price=None,
            price_note='Sold out' if sold_out else '',
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    def _parse_start(self, content: str) -> Optional[datetime]:
        m = self._START_RE.match(' '.join(content.split()))
        if not m:
            return None
        try:
            return datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3).upper()}",
                                     '%B %d, %Y %I:%M %p')
        except ValueError:
            return None

    def _sentence(self, text: str) -> str:
        text = self.clean_text(text)
        return text if not text or text[-1] in '.!?' else f'{text}.'
