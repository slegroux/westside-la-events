"""
Scraper for the Cicada Club (Downtown LA), a swing and jazz supper club.
Source: https://www.cicadarestaurant.com/calendar

A Wix site without a Wix Events blob: the calendar is a repeater of rich-text
blocks, one repeater item per show, whose element ids end in the item's UUID
(``comp-xxxx__<uuid>``). Per item, in order:

    title, "Friday, December 18, 2026", doors time, "Doors Open", "Showtime",
    show time, description, price text, (zero-width space), subtitle

The subtitle is the second half of the billing ("Esquires" + "Small Band").

The times are the catch. The server-rendered HTML shows them shifted by eight
hours (an 8:00 PM show reads "12:00 PM"); the browser corrects them. So the
page is fetched with Playwright (whose context is pinned to America/Los_Angeles)
and the plain-GET HTML is never used. If the browser fetch fails the scraper
returns nothing rather than fall back to the shifted times.

Times are never invented: the show time is the event time; if only doors is
given, doors is used and the description says so; with neither, the item is
skipped. Past items are dropped. Outside the Westside box: REGION = 'beyond'.
"""
import re
from collections import OrderedDict
from datetime import datetime
from typing import List, Optional

from bs4 import BeautifulSoup

from .base import LA_TZ, BaseScraper
from src.data.models import Event


_ITEM_SUFFIX = re.compile(r'__([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$')
_DATE_LINE = re.compile(r'^(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day,\s+([A-Z][a-z]+ \d{1,2}, \d{4})$')
_TIME_LINE = re.compile(r'^(\d{1,2}:\d{2}\s*[AP]M)$', re.IGNORECASE)
_PRICE_LINE = re.compile(r'^(?:show cover|admission|\$)', re.IGNORECASE)
_DOLLARS = re.compile(r'\$\s?(\d+(?:\.\d{1,2})?)')


class CicadaClubScraper(BaseScraper):
    """Shows at the Cicada Club, read from the calendar page's rich-text items."""

    REGION = 'beyond'

    BASE_URL = 'https://www.cicadarestaurant.com'
    CALENDAR_URL = 'https://www.cicadarestaurant.com/calendar'
    VENUE_NAME = 'Cicada Club'
    VENUE_ADDRESS = '617 S Olive St, Los Angeles, CA 90014'
    VENUE_LAT = 34.0478442
    VENUE_LNG = -118.2549032

    def __init__(self):
        super().__init__('Cicada Club')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Cicada Club...")
        html = self.fetch_page_js(self.CALENDAR_URL)
        if not html:
            self.log("Failed to fetch the calendar page")
            return []

        events: List[Event] = []
        for item in self._items(html):
            try:
                event = self._parse_item(item)
            except Exception as e:
                self.log(f"  x error parsing item {item[:2]}: {e}")
                continue
            if event:
                events.append(event)

        if not events:
            self.log("No upcoming shows found on the calendar page")
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    @staticmethod
    def _items(html: str) -> List[List[str]]:
        """Text of each rich-text element, grouped per repeater item, in page order."""
        items: 'OrderedDict[str, List[str]]' = OrderedDict()
        for el in BeautifulSoup(html, 'lxml').select('[data-testid="richTextElement"]'):
            m = _ITEM_SUFFIX.search(el.get('id', ''))
            if not m:
                continue
            text = ' '.join(el.get_text(' ').replace('​', ' ').split())
            if text:
                items.setdefault(m.group(1), []).append(text)
        return list(items.values())

    def _parse_item(self, lines: List[str]) -> Optional[Event]:
        date_idx = next((i for i, t in enumerate(lines) if _DATE_LINE.match(t)), None)
        if date_idx is None or date_idx == 0:
            return None
        title = lines[date_idx - 1]
        day = datetime.strptime(_DATE_LINE.match(lines[date_idx]).group(1), '%B %d, %Y')

        doors = show = None
        for i, t in enumerate(lines):
            if t.lower() == 'doors open' and i > 0 and _TIME_LINE.match(lines[i - 1]):
                doors = self._clock(lines[i - 1])
            elif t.lower() == 'showtime' and i + 1 < len(lines) and _TIME_LINE.match(lines[i + 1]):
                show = self._clock(lines[i + 1])
        start_clock = show or doors
        if not start_clock:
            self.log(f"  - no time given, skipping: {title} on {day:%Y-%m-%d}")
            return None
        start = day.replace(hour=start_clock[0], minute=start_clock[1])
        if start < datetime.now(LA_TZ).replace(tzinfo=None):
            return None

        body_start = max(i for i, t in enumerate(lines) if _TIME_LINE.match(t) or t.lower() in ('doors open', 'showtime')) + 1
        rest = lines[body_start:]
        price_idx = next((i for i, t in enumerate(rest) if _PRICE_LINE.match(t)), None)
        description = ' '.join(rest[:price_idx] if price_idx is not None else rest[:1])
        price_text = rest[price_idx] if price_idx is not None else ''
        tail = rest[price_idx + 1:] if price_idx is not None else rest[1:]
        subtitle = tail[-1] if tail else ''
        if subtitle:
            title = f'{title} {subtitle}'

        if not show:
            note = f"Doors open at {doors[2]}; showtime not listed."
            description = f'{description} {note}'.strip()

        amounts = [float(a) for a in _DOLLARS.findall(price_text)]
        price_note = price_text.split(' Diners,')[0][:120].strip() if amounts else ''

        return self.create_event(
            title=title,
            description=description,
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            url=f'{self.CALENDAR_URL}#{start:%Y-%m-%dT%H:%M}',
            category='Music',
            price=min(amounts) if amounts else None,
            price_note=price_note,
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    @staticmethod
    def _clock(text: str):
        """'6:30 PM' -> (18, 30, '6:30 PM')."""
        m = re.match(r'(\d{1,2}):(\d{2})\s*([AP])M', text.strip(), re.IGNORECASE)
        hour = int(m.group(1)) % 12 + (12 if m.group(3).upper() == 'P' else 0)
        return hour, int(m.group(2)), text.strip()
