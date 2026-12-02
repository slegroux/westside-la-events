"""
Scraper for the Saban Theatre (Beverly Hills).
Source: https://wheremusicmeetsthesoul.com/saban-beverly-hills/

(sabantheatre.com / .org are framesets that point at this WordPress page.)

The listing page carries one schema.org ``Event`` JSON-LD block per upcoming
show. Quirks handled here:
- ``startDate`` is not zero-padded ("2026-12-6T17:30-8:00", "2027-1-22T18:00-8:00")
  and its offset is always -8:00, even for summer dates. We parse the digits
  leniently and keep the clock time as LA-local, ignoring the offset.
- ``startDate`` is the doors time; the description states "Doors 6pm ... Show
  7pm" (or "Headliner 8pm"), so the show time replaces it when stated.
- ``endDate`` is a 23:00 placeholder, so it is not used.
- ``eventStatus`` of Rescheduled / Cancelled / Postponed marks a date that is no
  longer happening (the new date is listed as its own show); those are skipped.
- Ticket prices are free text in the description ("$70 / $100 + applicable
  fees"); the first stated group becomes the price range.
"""
import html as html_lib
import json
import re
from datetime import datetime
from typing import List, Optional

from .base import BaseScraper
from src.data.models import Event


class SabanTheatreScraper(BaseScraper):
    """Scraper for The Saban Theatre's own events listing."""

    BASE_URL = 'https://wheremusicmeetsthesoul.com'
    LISTING_URL = 'https://wheremusicmeetsthesoul.com/saban-beverly-hills/'

    # 8440 Wilshire Blvd is inside the Westside box (default region).
    VENUE_NAME = 'The Saban Theatre'
    VENUE_ADDRESS = '8440 Wilshire Blvd, Beverly Hills, CA 90211'
    VENUE_LAT = 34.0648048
    VENUE_LNG = -118.3749410

    DESCRIPTION_MAX_CHARS = 600

    _LD_RE = re.compile(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S
    )
    # "2026-12-6T17:30-8:00": unpadded month/day/hour.
    _START_RE = re.compile(r'^(\d{4})-(\d{1,2})-(\d{1,2})T(\d{1,2}):(\d{2})')
    _SHOW_TIME_RE = re.compile(
        r'Doors\s*(?:open\s*)?(?:at\s*)?\d{1,2}(?::\d{2})?\s*[ap]m\W{0,5}'
        r'(?:Show|Headliner|Concert|Curtain)\s*(?:at\s*)?(\d{1,2})(?::(\d{2}))?\s*([ap])m',
        re.I,
    )
    _DOORS_RE = re.compile(r'Doors\s*(?:open\s*)?(?:at\s*)?(\d{1,2}(?::\d{2})?\s*[ap]m)', re.I)
    _PRICE_GROUP_RE = re.compile(r'\$\d[\d,]*(?:\.\d\d)?(?:\s*(?:/|–|-|to)\s*\$\d[\d,]*(?:\.\d\d)?)*')
    _CANCELLED = ('cancel', 'resched', 'postpone')

    def __init__(self):
        super().__init__('Saban Theatre')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of The Saban Theatre...")
        events: List[Event] = []

        page = self.fetch_page(self.LISTING_URL)
        if not page:
            self.log("Failed to fetch Saban Theatre listing page")
            return events

        items = self._events(page)
        self.log(f"Found {len(items)} Event block(s)")

        now = datetime.now()
        seen_urls = set()
        seen_keys = set()
        for item in items:
            try:
                event = self._build_event(item, seen_urls)
            except Exception as e:
                self.log(f"  ✗ error parsing '{item.get('name', '')}': {e}")
                continue
            if not event:
                continue
            if event.event_date < now:
                continue
            key = (event.title.lower(), event.event_date)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            events.append(event)

        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _events(self, page: str) -> List[dict]:
        found: List[dict] = []
        for raw in self._LD_RE.findall(page):
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            for obj in data if isinstance(data, list) else [data]:
                if isinstance(obj, dict) and obj.get('@type') == 'Event':
                    found.append(obj)
        return found

    def _build_event(self, item: dict, seen_urls: set) -> Optional[Event]:
        title = html_lib.unescape(str(item.get('name') or '')).strip()
        status = str(item.get('eventStatus') or '').lower()
        if not title:
            return None
        if any(word in status for word in self._CANCELLED):
            self.log(f"  - skipping '{title}': {status.rsplit('/', 1)[-1]}")
            return None

        m = self._START_RE.match(str(item.get('startDate') or ''))
        if not m:
            self.log(f"  - skipping '{title}': no parseable startDate")
            return None
        year, month, day, hour, minute = (int(g) for g in m.groups())
        start = datetime(year, month, day, hour, minute)

        description = re.sub(
            r'\s+', ' ', html_lib.unescape(str(item.get('description') or ''))
        ).strip()

        # startDate is the doors time; prefer the stated show time.
        doors_note = ''
        show = self._SHOW_TIME_RE.search(description)
        if show:
            h, mi, ap = int(show.group(1)), int(show.group(2) or 0), show.group(3).lower()
            h = h % 12 + (12 if ap == 'p' else 0)
            start = start.replace(hour=h, minute=mi)
            doors = self._DOORS_RE.search(description)
            if doors:
                doors_note = f"Doors {doors.group(1).lower().replace(' ', '')}. "

        # Read the price from the whole text before it is cut for display.
        price, price_note = self._price(description)
        if len(description) > self.DESCRIPTION_MAX_CHARS:
            description = description[:self.DESCRIPTION_MAX_CHARS].rsplit(' ', 1)[0] + '…'
        description = doors_note + description

        url = str(item.get('url') or self.LISTING_URL).strip()
        if url in seen_urls:
            url = f"{url}#{start:%Y-%m-%dT%H:%M}"
        seen_urls.add(url)

        category = 'Comedy' if 'comedy' in title.lower() else 'Music'

        return self.create_event(
            title=title,
            description=description,
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            url=url,
            image_url=str(item.get('image') or '').strip(),
            category=category,
            price=price,
            price_note=price_note,
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    def _price(self, description: str):
        """(price, price_note) from the first "$a / $b" group in the text."""
        m = self._PRICE_GROUP_RE.search(description)
        if not m:
            return None, ''
        amounts = [float(a.replace(',', '')) for a in re.findall(r'\$(\d[\d,]*(?:\.\d\d)?)', m.group(0))]
        low, high = min(amounts), max(amounts)
        if high > low:
            return low, f"${low:g}–${high:g}"
        return low, ''
