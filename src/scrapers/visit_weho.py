"""
Scraper for Visit West Hollywood's events calendar.
Source: https://www.visitwesthollywood.com/events/

The site is WordPress, and its calendar is a public, unauthenticated REST
collection (`wp/v2/events`) fed from DoStuff (dolosangeles.com). Each item
carries epoch start/end timestamps, a price/free/sold-out flag and a `venue`
taxonomy term (name, address, usually lat/lng). It is the city's tourism
calendar, dominated by Sunset Strip clubs, comedy rooms and big theaters.

West Hollywood straddles the Westside box's north edge (lat 34.09), so the
region is decided per event from its venue's coordinates: inside the box goes
on the Westside tab, elsewhere in LA County on the Beyond tab, and anything
outside the county is dropped. Venues we already scrape directly are skipped.
"""
import html
import re
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

import config
from .base import BaseScraper
from src.data.models import Event
from src.utils.geo_filter import (
    is_in_coverage_area,
    is_in_la_county,
    validate_event_location,
)

LA_TZ = ZoneInfo('America/Los_Angeles')

# Venues with their own scraper (or one landing in the same batch). Matched as
# lowercase substrings of the feed's venue name.
SKIP_VENUES = (
    'the roxy', 'troubadour', 'el rey theatre', 'zebulon',
    'mak center', 'louis stern', 'karma',
    'hotel june', '1 hotel west hollywood', 'hollywood roosevelt',
    'wallis annenberg', 'getty center',
    'hollywood improv', 'laugh factory', 'comedy store',
    'west hollywood library', 'lacma', 'new beverly', 'moca pacific design', 'one gallery',
)

# Placeholder listings with no act yet ("Artist & Date to be Announced").
_PLACEHOLDER_RE = re.compile(r'\b(to be announced|tba|tbd)\b', re.IGNORECASE)

# West Hollywood street events often have no coordinates, and the geocoder can
# resolve "Santa Monica Boulevard" to Santa Monica. A West Hollywood address
# geocoded outside the city is placed at the city's centre instead.
WEHO_BOX = (34.072, 34.100, -118.396, -118.344)   # lat min/max, lng min/max
WEHO_CENTER = (34.0880, -118.3700)                 # Santa Monica Blvd at San Vicente

# Feed category -> our category, in priority order (first match wins).
CATEGORY_MAP = (
    ('Comedic Events', 'Comedy'),
    ('Comedy', 'Comedy'),
    ('Theatre & Performing Arts', 'Theater'),
    ('DJ / Parties', 'Nightlife'),
    ('Happy Hours / Themed Nights', 'Nightlife'),
    ('Concert / Music Festival', 'Music'),
    ('Music', 'Music'),
    ('Cultural / Community', 'Community'),
)


class VisitWestHollywoodScraper(BaseScraper):
    """Scraper for Visit West Hollywood via its WordPress REST events feed."""

    API = 'https://www.visitwesthollywood.com/wp-json/wp/v2'
    PER_PAGE = 100
    MAX_PAGES = 15            # the feed is ~12 pages today
    MAX_VENUE_PAGES = 3
    TIME_BUDGET = 80          # seconds, well under the runner's 120 s timeout
    MAX_SPAN_DAYS = 7         # a longer end date is a feed error, not a run

    def __init__(self):
        super().__init__('Visit West Hollywood')
        self._venues: Dict[int, dict] = {}
        self._categories: Dict[int, str] = {}

    def scrape(self) -> List[Event]:
        """Read the REST feed and build one event per upcoming item."""
        self.log("Starting scrape...")
        started = time.monotonic()

        self._venues = self._load_venues()
        self._categories = self._load_categories()
        if not self._venues:
            self.log("No venues returned; cannot locate events")
            return []

        today = datetime.now(LA_TZ).replace(tzinfo=None).replace(
            hour=0, minute=0, second=0, microsecond=0)
        events: List[Event] = []
        seen = set()
        skipped = {'venue': 0, 'past': 0, 'status': 0, 'area': 0, 'bad': 0}

        # The runner deletes a source's stored upcoming events that a run does
        # not return, so a run that could not read the whole feed returns
        # nothing (keeping what is stored) rather than a partial list.
        total_pages = None
        page = 1
        while True:
            if time.monotonic() - started > self.TIME_BUDGET or page > self.MAX_PAGES:
                self.log(f"Stopped at page {page} of {total_pages} (time budget or page cap); "
                         "returning nothing so stored events are kept")
                return []
            items, pages = self._events_page(page)
            if items is None:
                self.log(f"Failed to read page {page}; returning nothing so stored events are kept")
                return []
            total_pages = total_pages or pages
            for item in items:
                event = self._parse_item(item, today, skipped)
                if event and event.url not in seen:
                    seen.add(event.url)
                    events.append(event)
            if not items or page >= (total_pages or page):
                break
            page += 1

        self.log(f"Found {len(events)} events; skipped {skipped}")
        return events

    def _events_page(self, page: int):
        """(items, total pages) for one feed page, or (None, None) on failure."""
        url = (f'{self.API}/events?per_page={self.PER_PAGE}&page={page}'
               '&_fields=id,link,title,content,meta,venue,event_category')
        try:
            resp = self.session.get(url, timeout=config.SCRAPER_CONFIG['timeout_seconds'])
            if resp.status_code != 200:
                self.log(f"Feed page {page}: HTTP {resp.status_code}")
                return None, None
            items = resp.json()
            pages = int(resp.headers.get('X-WP-TotalPages') or 0) or None
        except Exception as e:
            self.log(f"Feed page {page}: {e}")
            return None, None
        return (items if isinstance(items, list) else None), pages

    # ----- feed taxonomies -----

    def _load_venues(self) -> Dict[int, dict]:
        venues = {}
        for page in range(1, self.MAX_VENUE_PAGES + 1):
            items = self.fetch_json(
                f'{self.API}/venue?per_page=100&page={page}&_fields=id,name,meta',
                method='GET',
            )
            if not items:
                break
            for v in items:
                venues[v['id']] = self._venue_info(v)
            if len(items) < 100:
                break
        return venues

    def _load_categories(self) -> Dict[int, str]:
        items = self.fetch_json(
            f'{self.API}/event_category?per_page=100&_fields=id,name', method='GET'
        ) or []
        return {c['id']: html.unescape(c['name']) for c in items}

    def _venue_info(self, term: dict) -> dict:
        meta = term.get('meta') or {}
        name = html.unescape(term.get('name', '')).strip()
        address = (meta.get('vwh_venue_address') or '').strip()
        city = (meta.get('vwh_venue_city') or '').strip()
        if city and city.lower() not in address.lower():
            tail = ' '.join(x for x in (meta.get('vwh_venue_state'),
                                        meta.get('vwh_venue_zip')) if x)
            address = ', '.join(x for x in (address, city, tail) if x)
        return {
            'name': name,
            'address': address,
            'lat': self._float(meta.get('vwh_venue_lat')),
            'lng': self._float(meta.get('vwh_venue_lng')),
            'region': None,
            'located': False,
        }

    @staticmethod
    def _float(value) -> Optional[float]:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    # ----- one item -----

    def _locate(self, venue: dict) -> None:
        """Fill in the venue's coordinates (geocoding once) and its region."""
        if venue['located']:
            return
        venue['located'] = True
        if venue['lat'] is None or venue['lng'] is None:
            coords = self.geocoding_service.geocode_with_fallback(
                venue['address'], venue_name=venue['name'])
            if coords:
                venue['lat'], venue['lng'] = coords
                lat0, lat1, lng0, lng1 = WEHO_BOX
                in_weho = lat0 <= coords[0] <= lat1 and lng0 <= coords[1] <= lng1
                if 'west hollywood' in (venue['address'] or '').lower() and not in_weho:
                    self.log(f"Geocode for {venue['name']!r} fell outside West Hollywood "
                             f"{coords}; using the city centre")
                    venue['lat'], venue['lng'] = WEHO_CENTER
        lat, lng = venue['lat'], venue['lng']
        if lat is not None and lng is not None:
            if is_in_coverage_area(lat, lng):
                venue['region'] = 'westside'
            elif is_in_la_county(lat, lng):
                venue['region'] = 'beyond'
        else:
            ok, _ = validate_event_location(
                address=venue['address'], venue_name=venue['name'])
            venue['region'] = 'westside' if ok else 'beyond'

    def _parse_item(self, item: dict, today: datetime, skipped: dict) -> Optional[Event]:
        meta = item.get('meta') or {}
        if (meta.get('vwh_event_status') != 'scheduled' or meta.get('vwh_event_ignored')
                or meta.get('vwh_event_dates_tba')):
            skipped['status'] += 1
            return None

        start = self._local(meta.get('vwh_event_start_ts'), meta)
        if start is None:
            skipped['bad'] += 1
            return None
        if start < today:
            skipped['past'] += 1
            return None

        title = html.unescape((item.get('title') or {}).get('rendered', '')).strip()
        if _PLACEHOLDER_RE.search(title):
            skipped['status'] += 1
            return None

        venue = self._venues.get((item.get('venue') or [None])[0])
        if not venue:
            skipped['bad'] += 1
            return None
        if any(k in venue['name'].lower() for k in SKIP_VENUES):
            skipped['venue'] += 1
            return None

        self._locate(venue)
        if venue['region'] is None:
            self.log(f"Dropping out-of-county venue {venue['name']}")
            skipped['area'] += 1
            return None

        end = self._local(meta.get('vwh_event_end_ts'), meta)
        if end is not None and not (start < end <= start + timedelta(days=self.MAX_SPAN_DAYS)):
            end = None

        price, price_note = None, ''
        if meta.get('vwh_event_sold_out'):
            price_note = 'Sold out'
        elif meta.get('vwh_event_price'):
            price = self._float(str(meta['vwh_event_price']).lstrip('$'))
            if price is None:
                price_note = str(meta['vwh_event_price'])

        description = self.parse_html(
            (item.get('content') or {}).get('rendered', '')).get_text(' ', strip=True)

        return self.create_event(
            title=title,
            description=description[:600],
            venue_name=venue['name'],
            address=venue['address'],
            event_date=start,
            end_date=end,
            url=item.get('link', ''),
            image_url=meta.get('vwh_event_image_url') or '',
            category=self._category(item),
            price=price,
            is_free=bool(meta.get('vwh_event_is_free')),
            price_note=price_note,
            latitude=venue['lat'],
            longitude=venue['lng'],
            region=venue['region'],
        )

    @staticmethod
    def _local(ts, meta: dict) -> Optional[datetime]:
        """Epoch seconds -> naive local time in the event's own timezone."""
        if not ts:
            return None
        try:
            tz = ZoneInfo(meta.get('vwh_event_timezone') or 'America/Los_Angeles')
            return datetime.fromtimestamp(int(ts), tz).replace(tzinfo=None)
        except (ValueError, OverflowError, OSError, KeyError):
            return None

    def _category(self, item: dict) -> str:
        names = {self._categories.get(c) for c in item.get('event_category') or []}
        for feed_name, ours in CATEGORY_MAP:
            if feed_name in names:
                return ours
        return ''
