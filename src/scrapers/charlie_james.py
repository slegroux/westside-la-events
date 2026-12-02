"""
Scraper for Charlie James Gallery (Chinatown).
Source: https://www.cjamesgallery.com/exhibitions

Beyond the Westside. The site is a Squarespace *blog* collection, not an events
collection: `?format=json` returns `items` (a page of one) with no `upcoming`
and no structured dates. Each post's text carries the run ("november 20, 2026 -
January 2, 2027") and sometimes a reception ("OPENING RECEPTION: november 20,
5-8pm"), so those are read with artlogic's date parsers. Items come newest
first; a few pages are followed and shows that have closed are dropped.
"""
import json
import re
from datetime import datetime, timedelta
from typing import List, Optional

from .artlogic import _DASH, _MONTH_RE, parse_date_range
from .beyond_galleries import BeyondGalleryMixin
from .squarespace_events import SquarespaceEventsScraper
from src.data.models import Event

_RANGE_RE = re.compile(
    rf'\b{_MONTH_RE}\.?\s+\d{{1,2}}(?:,?\s+\d{{4}})?{_DASH}(?:{_MONTH_RE}\.?\s+)?\d{{1,2}},?\s+\d{{4}}',
    re.I,
)


class CharlieJamesGalleryScraper(BeyondGalleryMixin, SquarespaceEventsScraper):
    """Charlie James Gallery's exhibitions blog (Squarespace)."""

    SOURCE_NAME = 'Charlie James Gallery'
    COLLECTION_URL = 'https://www.cjamesgallery.com/exhibitions'
    BASE_URL = 'https://www.cjamesgallery.com'
    VENUE_NAME = 'Charlie James Gallery'
    VENUE_ADDRESS = '969 Chung King Rd, Los Angeles, CA 90012'
    VENUE_LAT = 34.066589
    VENUE_LNG = -118.2382615

    # The collection serves one post per page, newest first. Shows still on
    # view can sit several posts down once newer shows are announced, so page
    # on until two posts in a row closed over a month ago (or the cap).
    MAX_PAGES = 10
    STOP_AFTER_CLOSED_DAYS = 30

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Charlie James Gallery...")
        events: List[Event] = []
        seen = set()
        url = f'{self.COLLECTION_URL}?format=json'
        long_closed = 0
        cutoff = datetime.now() - timedelta(days=self.STOP_AFTER_CLOSED_DAYS)
        for _ in range(self.MAX_PAGES):
            raw = self.fetch_page(url)
            if not raw:
                self.log(f"Failed to fetch {url}")
                break
            try:
                data = json.loads(raw)
                items = data.get('items') or []
                next_url = (data.get('pagination') or {}).get('nextPageUrl')
            except (ValueError, AttributeError) as e:
                self.log(f"Unrecognised collection response ({e}); stopping")
                break
            for item in items:
                end = self._run_end(item)
                long_closed = long_closed + 1 if (end is not None and end < cutoff) else 0
                try:
                    built = self._build_events(item)
                except Exception as e:
                    self.log(f"  x error building '{item.get('title')}': {e}")
                    continue
                for event in built:
                    if event.url not in seen:
                        seen.add(event.url)
                        events.append(event)
            if not next_url or long_closed >= 2:
                break
            url = f'{self.BASE_URL}{next_url}{"&" if "?" in next_url else "?"}format=json'

        self.log(f"Scraped {len(events)} event(s)")
        return events

    def _run_end(self, item: dict) -> Optional[datetime]:
        """Closing date of the show a post announces, if it states a run."""
        text = self.parse_html(item.get('body') or '').get_text('\n')
        m = _RANGE_RE.search(text)
        span = parse_date_range(m.group(0)) if m else None
        if not span:
            return None
        end = span[1]
        return end if isinstance(end, datetime) else datetime.combine(end, datetime.min.time())

    def _build_events(self, item: dict) -> List[Event]:
        title = self.clean_text(item.get('title'))
        body = self.parse_html(item.get('body') or '')
        for tag in body(['style', 'script']):
            tag.decompose()
        text = re.sub(r'\n\s*\n+', '\n', body.get_text('\n'))

        m = _RANGE_RE.search(text)
        span = parse_date_range(m.group(0)) if m else None
        if not (title and span):
            self.log(f"  - no parseable run dates, skipping: {title or item.get('urlId')}")
            return []
        start, end = span

        artist = ''
        strong = self.parse_html(item.get('excerpt') or '').find('strong')
        if strong:
            artist = self.clean_text(strong.get_text(' '))
        full_title = f'{artist}: {title}' if artist and artist.lower() not in title.lower() else title
        url = self.normalize_url(item.get('fullUrl') or '', self.BASE_URL) or self.COLLECTION_URL
        return self.show_events(
            title=full_title,
            description=f'{full_title}, on view at Charlie James Gallery through {end:%B %-d, %Y}.',
            start=start,
            end=end,
            url=url,
            image_url=item.get('assetUrl') or '',
            reception_text=text,
        )
