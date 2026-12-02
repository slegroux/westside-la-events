"""
Shared scraper for AEG / Goldenvoice-operated LA venues.

Each venue's homepage (theroxy.com, theelrey.com, fondatheatre.com,
thenovodtla.com) names a public static JSON file that feeds its own calendar:

    https://aegwebprod.blob.core.windows.net/json/events/{siteId}/events.json

It needs no key or special headers. The payload is ``{"meta": ..., "events":
[...]}``; each event carries LA-local ``eventDateTime`` and ``doorDateTime``,
``title.headlinersText`` / ``supportingText``, a ``ticketing`` block (status and
AXS URL), ``ticketPriceLow`` / ``ticketPriceHigh`` and a ``media`` map.

Notes on the data:
- Prices are "$0" for every event in practice (AXS does not publish them), so
  a zero range is treated as "unknown" and leaves ``price_note`` empty.
- ``ticketing.status`` is "Buy Tickets", "Get Tickets", "Coming Soon" (a dated
  show whose on-sale hasn't started; kept) or "Cancelled" (dropped).

Subclasses only set the venue constants; the Roxy, El Rey, Fonda and Novo
register as separate sources. A venue outside the Westside box sets
``REGION = 'beyond'``.
"""
import re
from datetime import datetime
from typing import Dict, List, Optional

from .base import BaseScraper
from src.data.models import Event


class AEGVenueScraper(BaseScraper):
    """Scraper for one AEG venue via its static events.json (set by subclass)."""

    SITE_ID = 0
    VENUE_NAME = ''
    VENUE_ADDRESS = ''
    VENUE_LAT = 0.0
    VENUE_LNG = 0.0
    BASE_URL = ''

    FEED_URL = 'https://aegwebprod.blob.core.windows.net/json/events/{site_id}/events.json'

    BIO_MAX_CHARS = 400

    def __init__(self):
        super().__init__(self.VENUE_NAME)
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log(f"Starting scrape of {self.VENUE_NAME} (AEG events.json, site {self.SITE_ID})...")
        events: List[Event] = []

        data = self.fetch_json(self.FEED_URL.format(site_id=self.SITE_ID), method="GET")
        items = data.get('events') if isinstance(data, dict) else None
        if not isinstance(items, list):
            self.log("Failed to fetch or recognise the AEG events feed")
            return events
        self.log(f"Found {len(items)} listed event(s)")

        now = datetime.now()
        seen = set()
        skipped = {'cancelled': 0, 'undated': 0, 'past': 0}
        for item in items:
            if not isinstance(item, dict):
                continue
            try:
                status = str((item.get('ticketing') or {}).get('status') or '')
                if status.lower() == 'cancelled':
                    skipped['cancelled'] += 1
                    continue
                start = self._parse_dt(item.get('eventDateTime'))
                if not start:
                    skipped['undated'] += 1
                    continue
                if start < now:
                    skipped['past'] += 1
                    continue
                key = item.get('eventId') or (str(item.get('title')), start)
                if key in seen:
                    continue
                seen.add(key)
                event = self._build_event(item, start, status)
            except Exception as e:
                self.log(f"  ✗ error parsing event {item.get('eventId')}: {e}")
                continue
            if event:
                events.append(event)

        self.log(
            f"Scraped {len(events)} upcoming event(s) "
            f"(skipped {skipped['cancelled']} cancelled, {skipped['undated']} undated, "
            f"{skipped['past']} past)"
        )
        return events

    @staticmethod
    def _parse_dt(value) -> Optional[datetime]:
        """The feed's LA-local naive timestamp ("2026-12-02T20:30:00")."""
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value)).replace(tzinfo=None)
        except ValueError:
            return None

    @staticmethod
    def _money(value) -> Optional[float]:
        m = re.search(r'\d[\d,]*(?:\.\d+)?', str(value or ''))
        return float(m.group(0).replace(',', '')) if m else None

    def _price(self, item: dict, status: str):
        """(price, price_note) from the stated low/high; (None, '') when unknown."""
        if 'sold out' in status.lower():
            return None, 'Sold out'
        low = self._money(item.get('ticketPriceLow') or item.get('doorPriceLow'))
        high = self._money(item.get('ticketPriceHigh') or item.get('doorPriceHigh'))
        if not low:
            return None, ''
        if high and high > low:
            return low, f"${low:g}–${high:g}"
        return low, ''

    @staticmethod
    def _image(item: dict) -> str:
        """The widest image in the media map."""
        media = item.get('media')
        if not isinstance(media, dict):
            return ''
        sizes = [m for m in media.values() if isinstance(m, dict) and m.get('file_name')]
        if not sizes:
            return ''
        return max(sizes, key=lambda m: m.get('width') or 0)['file_name']

    def _description(self, item: dict, doors: Optional[datetime]) -> str:
        title = item.get('title') or {}
        parts: List[str] = []
        if title.get('supportingText'):
            parts.append(str(title['supportingText']).strip())
        if title.get('tour'):
            parts.append(f"Tour: {str(title['tour']).strip()}")
        if doors:
            parts.append(f"Doors {doors:%-I:%M %p}")
        if item.get('age'):
            parts.append(str(item['age']).strip())
        if title.get('presentedByText'):
            parts.append(str(title['presentedByText']).strip())
        text = '. '.join(p.rstrip('.') for p in parts if p)

        bio = item.get('bio') or item.get('description') or ''
        if bio:
            bio_text = self.parse_html(str(bio)).get_text(' ', strip=True)
            bio_text = re.sub(r'\s+([.,;:!?])', r'\1', bio_text)
            if len(bio_text) > self.BIO_MAX_CHARS:
                bio_text = bio_text[:self.BIO_MAX_CHARS].rsplit(' ', 1)[0] + '…'
            text = f"{text}\n{bio_text}" if text else bio_text
        return text

    def _build_event(self, item: dict, start: datetime, status: str) -> Optional[Event]:
        title_block = item.get('title') or {}
        title = (title_block.get('headlinersText') or title_block.get('eventTitleText') or '').strip()
        if not title:
            return None

        ticketing = item.get('ticketing') or {}
        url = ticketing.get('eventUrl') or ticketing.get('url') or self.BASE_URL
        price, price_note = self._price(item, status)

        return self.create_event(
            title=title,
            description=self._description(item, self._parse_dt(item.get('doorDateTime'))),
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            url=url,
            image_url=self._image(item),
            category='Music',
            price=price,
            price_note=price_note,
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )


class TheRoxyScraper(AEGVenueScraper):
    """The Roxy (Sunset Strip, West Hollywood)."""

    # 9009 W Sunset sits a hair north of the Westside box (lat 34.0909 > 34.0900).
    REGION = 'beyond'

    SITE_ID = 81
    VENUE_NAME = 'The Roxy'
    VENUE_ADDRESS = '9009 W Sunset Blvd, West Hollywood, CA 90069'
    VENUE_LAT = 34.0908951
    VENUE_LNG = -118.3879797
    BASE_URL = 'https://www.theroxy.com'


class ElReyTheatreScraper(AEGVenueScraper):
    """El Rey Theatre (Miracle Mile, inside the Westside box west of La Brea)."""

    SITE_ID = 25
    VENUE_NAME = 'El Rey Theatre'
    VENUE_ADDRESS = '5515 Wilshire Blvd, Los Angeles, CA 90036'
    VENUE_LAT = 34.0626321
    VENUE_LNG = -118.3489122
    BASE_URL = 'https://www.theelrey.com'


class FondaTheatreScraper(AEGVenueScraper):
    """The Fonda Theatre (Hollywood)."""

    REGION = 'beyond'

    SITE_ID = 18
    VENUE_NAME = 'Fonda Theatre'
    VENUE_ADDRESS = '6126 Hollywood Blvd, Los Angeles, CA 90028'
    VENUE_LAT = 34.1012784
    VENUE_LNG = -118.3232534
    BASE_URL = 'https://www.fondatheatre.com'


class TheNovoScraper(AEGVenueScraper):
    """The Novo (L.A. Live, downtown)."""

    REGION = 'beyond'

    SITE_ID = 17
    VENUE_NAME = 'The Novo'
    VENUE_ADDRESS = '800 W Olympic Blvd, Los Angeles, CA 90015'
    VENUE_LAT = 34.0446975
    VENUE_LNG = -118.2646054
    BASE_URL = 'https://www.thenovodtla.com'
