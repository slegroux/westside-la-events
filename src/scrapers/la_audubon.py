"""
Scraper for Los Angeles Audubon Society outings.
Source: https://www.laaudubon.org/calendar

The calendar is a Squarespace events collection in *calendar view*: its
``?format=json`` feed lists the items of one month under ``items`` (not
``upcoming``), and ``?month=<month>-<year>`` asks for another. This scraper
reads the current month and the next ``MONTHS_AHEAD``.

Outings meet at different places (Ballona Wetlands, Kenneth Hahn Recreation
Area, ...), so each item is placed from its own location: the venue is the
item's place name, and its map marker gives the coordinates when someone set
one. Squarespace pins an item with no location to a default point in New York;
that pin is ignored, and an item with neither a marker nor a street address is
skipped (logged). create_event then decides from the coordinates whether the
place is on the Westside.
"""
import html as html_lib
import json
from typing import List, Optional

from .squarespace_events import SquarespaceEventsScraper
from .weekly import la_now
from src.data.models import Event

# Squarespace's placeholder marker for an item with no location (New York).
_DEFAULT_MARKER = (40.7207559, -74.0007613)
_MONTHS = ('january', 'february', 'march', 'april', 'may', 'june', 'july',
           'august', 'september', 'october', 'november', 'december')


class LAAudubonScraper(SquarespaceEventsScraper):
    """Scraper for LA Audubon bird walks, counts and wetland open days."""

    SOURCE_NAME = 'LA Audubon'
    COLLECTION_URL = 'https://www.laaudubon.org/calendar'
    VENUE_NAME = 'Los Angeles Audubon Society'
    MONTHS_AHEAD = 2

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of LA Audubon...")
        now = la_now()
        items, seen_ids = [], set()
        for offset in range(self.MONTHS_AHEAD + 1):
            month_items = self._month_items(now.year, now.month - 1 + offset)
            for item in month_items:
                if item.get('id') not in seen_ids:
                    seen_ids.add(item.get('id'))
                    items.append(item)
        if not items:
            self.log("No calendar items found")
            return []
        events, seen = [], set()
        for item in items:
            try:
                event = self._parse_item(item)
            except Exception as e:
                self.log(f"  x error parsing '{item.get('title')}': {e}")
                continue
            if not event or (event.end_date or event.event_date) < now or event.url in seen:
                continue
            seen.add(event.url)
            events.append(event)
        self.log(f"Scraped {len(events)} upcoming event(s) from {len(items)} item(s)")
        return events

    def _month_items(self, year: int, month_index: int) -> list:
        year, month_index = year + month_index // 12, month_index % 12
        url = f'{self.COLLECTION_URL}?format=json&month={_MONTHS[month_index]}-{year}'
        raw = self.fetch_page(url)
        if not raw:
            self.log(f"Failed to fetch {_MONTHS[month_index]} {year}")
            return []
        try:
            return json.loads(raw).get('items') or []
        except (ValueError, AttributeError) as e:
            self.log(f"Unrecognised calendar response ({e}); skipping the month")
            return []

    def _item_venue(self, item: dict):
        loc = item.get('location') if isinstance(item.get('location'), dict) else {}
        place = self.clean_text(html_lib.unescape(loc.get('addressTitle') or ''))
        street = self.clean_text(loc.get('addressLine1') or '')
        city = self.clean_text(loc.get('addressLine2') or '')
        marker = self._marker(loc)
        if not place or (not street and marker is None):
            return None
        address = ', '.join(part for part in (street, city) if part)
        return (place, address, *(marker or (None, None)))

    @staticmethod
    def _marker(loc: dict) -> Optional[tuple]:
        lat, lng = loc.get('markerLat'), loc.get('markerLng')
        if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
            return None
        if (round(lat, 4), round(lng, 4)) == tuple(round(v, 4) for v in _DEFAULT_MARKER):
            return None
        return lat, lng
