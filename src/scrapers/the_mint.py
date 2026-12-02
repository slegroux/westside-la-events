"""
Scraper for The Mint (Pico / Mid-City music club, 6010 W Pico Blvd).
Source: https://themintla.com/

The homepage links to each upcoming show at ``/listing/<slug>/`` (the
``/events/`` calendar is filled by JavaScript, and the ticket widget is DICE,
which is not used here). Each listing page carries:
- schema.org ``Event`` JSON-LD: ``name``, ``startDate`` (the DOORS time, with a
  correct offset), ``description``, ``image``. Its ``endDate`` is unreliable
  (sometimes earlier than the start) and is ignored.
- a lineup panel: "Doors open - 7:45 PM", then one "<act> - <time>" line per
  set, in running order. The first set time is used as the show time.
- a tickets table: one row per ticket type with its price. Add-ons (tables,
  booths, VIP) are left out of the price range.

Events link to their own listing page.
"""
import json
import re
from datetime import datetime
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo

from .base import BaseScraper
from src.data.models import Event

LA_TZ = ZoneInfo('America/Los_Angeles')


class TheMintScraper(BaseScraper):
    """Scraper for The Mint's homepage listing plus per-show pages."""

    BASE_URL = 'https://themintla.com'

    # 6010 W Pico Blvd is inside the Westside box (default region).
    VENUE_NAME = 'The Mint'
    VENUE_ADDRESS = '6010 W Pico Blvd, Los Angeles, CA 90035'
    VENUE_LAT = 34.0522258
    VENUE_LNG = -118.3716023

    MAX_LISTINGS = 40  # cap on detail fetches (the homepage links ~9)
    DESCRIPTION_MAX_CHARS = 500

    _LISTING_RE = re.compile(r'href="(https://themintla\.com/listing/[^"#?]+/?)"')
    _LD_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
    _SET_RE = re.compile(r'^(.*?)\s*-\s*(\d{1,2})(?::(\d{2}))?\s*([AP])M$', re.I)
    _NON_ADMISSION = re.compile(r'add[\s-]?on|table|booth|vip', re.I)

    def __init__(self):
        super().__init__('The Mint')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of The Mint...")
        events: List[Event] = []

        home = self.fetch_page(self.BASE_URL + '/')
        if not home:
            self.log("Failed to fetch The Mint homepage")
            return events

        urls = list(dict.fromkeys(self._LISTING_RE.findall(home)))[:self.MAX_LISTINGS]
        self.log(f"Found {len(urls)} listing link(s)")
        if not urls:
            return events

        self.prefetch_pages(urls)

        now = datetime.now()
        seen = set()
        for url in urls:
            try:
                event = self._build_event(url)
            except Exception as e:
                self.log(f"  ✗ error parsing {url}: {e}")
                continue
            if not event:
                continue
            if event.event_date < now:
                continue
            key = (event.title.lower(), event.event_date)
            if key in seen:
                continue
            seen.add(key)
            events.append(event)

        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _event_ld(self, page: str) -> Optional[dict]:
        for raw in self._LD_RE.findall(page):
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            for obj in data if isinstance(data, list) else [data]:
                if isinstance(obj, dict) and obj.get('@type') == 'Event':
                    return obj
        return None

    @staticmethod
    def _clock(m: re.Match) -> Tuple[int, int]:
        hour = int(m.group(2)) % 12 + (12 if m.group(4).upper() == 'P' else 0)
        return hour, int(m.group(3) or 0)

    def _lineup(self, soup) -> Tuple[Optional[Tuple[int, int]], List[Tuple[str, Tuple[int, int]]]]:
        """(doors (h, m) or None, [(act, (h, m)), ...] in running order)."""
        doors = None
        sets: List[Tuple[str, Tuple[int, int]]] = []
        for el in soup.select('.singleListing__lineupListItem'):
            m = self._SET_RE.match(re.sub(r'\s+', ' ', el.get_text(' ', strip=True)))
            if not m:
                continue
            if m.group(1).lower().startswith('doors'):
                doors = self._clock(m)
            else:
                sets.append((m.group(1).strip(), self._clock(m)))
        return doors, sets

    def _price(self, soup) -> Tuple[Optional[float], bool, str]:
        """(price, is_free, price_note) from admission rows of the tickets table."""
        amounts: List[float] = []
        for row in soup.select('.ticketsTable__row'):
            label = row.select_one('.plotDisplayBlock')
            price = row.select_one('.ticketsTable__price')
            if not price or (label and self._NON_ADMISSION.search(label.get_text())):
                continue
            m = re.search(r'\d[\d,]*(?:\.\d+)?', price.get_text())
            if m:
                amounts.append(float(m.group(0).replace(',', '')))
        if not amounts:
            return None, False, ''
        low, high = min(amounts), max(amounts)
        if high == 0:
            return None, True, ''
        if high > low:
            return low, False, f"${low:g}–${high:g}"
        return low, False, ''

    def _build_event(self, url: str) -> Optional[Event]:
        page = self.fetch_page(url, retry=1)
        if not page:
            self.log(f"  - no page for {url}")
            return None
        ld = self._event_ld(page)
        if not ld or not ld.get('name'):
            self.log(f"  - no Event JSON-LD on {url}")
            return None

        try:
            door_dt = datetime.fromisoformat(str(ld.get('startDate')))
        except ValueError:
            self.log(f"  - skipping '{ld.get('name')}': undated")
            return None
        if door_dt.tzinfo:
            door_dt = door_dt.astimezone(LA_TZ).replace(tzinfo=None)

        soup = self.parse_html(page)
        doors, sets = self._lineup(soup)

        # startDate is the doors time; use the first set when it is not earlier.
        start = door_dt
        if sets:
            show = door_dt.replace(hour=sets[0][1][0], minute=sets[0][1][1])
            if show >= door_dt:
                start = show

        parts: List[str] = []
        if doors:
            parts.append(f"Doors {datetime(2000, 1, 1, *doors):%-I:%M %p}")
        if sets:
            parts.append('Sets: ' + ', '.join(
                f"{act} {datetime(2000, 1, 1, *t):%-I:%M %p}" for act, t in sets))
        blurb = re.sub(r'\s+', ' ', str(ld.get('description') or '')).strip()
        if len(blurb) > self.DESCRIPTION_MAX_CHARS:
            blurb = blurb[:self.DESCRIPTION_MAX_CHARS].rsplit(' ', 1)[0] + '…'
        description = '. '.join(parts) + ('\n' if parts and blurb else '') + blurb

        price, is_free, price_note = self._price(soup)
        image = ld.get('image')
        if isinstance(image, list):
            image = image[0] if image else ''

        return self.create_event(
            title=str(ld['name']).strip(),
            description=description,
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            url=str(ld.get('url') or url),
            image_url=str(image or ''),
            category='Music',
            price=price,
            is_free=is_free,
            price_note=price_note,
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )
