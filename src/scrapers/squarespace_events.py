"""
Shared parser for Squarespace *events collections*.

Any Squarespace events collection answers ``<collection url>?format=json`` with
the page's data as JSON; ``upcoming[]`` lists the future items, each with its
``startDate`` / ``endDate`` as UTC epoch milliseconds, ``title``, an HTML
``excerpt``, a site-relative ``fullUrl`` and a cover image in ``assetUrl``.
(Squarespace caps ``upcoming[]`` at one page of 30 and has no way to ask for
the next one, so far-future items appear as the nearer ones pass.)

A venue is a subclass that only sets the collection URL and the venue
constants. This is different from ``BergamotStationScraper``, which reads a
hand-authored Squarespace *page*, not a collection.
"""
import html as html_lib
import json
import re
from datetime import datetime
from typing import List, Optional

from .base import BaseScraper, LA_TZ
from src.data.models import Event


class SquarespaceEventsScraper(BaseScraper):
    """Base scraper for a Squarespace events collection of one fixed venue."""

    SOURCE_NAME = ''
    COLLECTION_URL = ''   # e.g. 'https://www.example.com/music'
    VENUE_NAME = ''
    VENUE_ADDRESS = ''
    VENUE_LAT: Optional[float] = None
    VENUE_LNG: Optional[float] = None
    CATEGORY = ''

    # Items whose title matches are housekeeping (closures, private bookings),
    # not public events.
    SKIP_TITLE_RE: Optional[re.Pattern] = None

    # Squarespace's own start time is often the doors time. When set, the first
    # match in the excerpt text (group 1 = a clock time such as "7:30pm")
    # replaces the start's time of day, on the same LA date.
    SHOW_TIME_RE: Optional[re.Pattern] = None

    # Excerpt lines that are calls to action, not description.
    _BOILERPLATE_RE = re.compile(r'^(reserve now|buy tickets?|here\.?)$', re.I)
    _CLOCK_RE = re.compile(r'(\d{1,2})(?::(\d{2}))?\s*([ap])m', re.I)

    def __init__(self):
        super().__init__(self.SOURCE_NAME)
        self.base_url = self.COLLECTION_URL

    def scrape(self) -> List[Event]:
        self.log(f"Starting scrape of {self.SOURCE_NAME}...")
        raw = self.fetch_page(f'{self.COLLECTION_URL}?format=json')
        if not raw:
            self.log(f"Failed to fetch {self.SOURCE_NAME} collection JSON")
            return []
        try:
            items = json.loads(raw).get('upcoming') or []
        except (ValueError, AttributeError) as e:
            self.log(f"Unrecognised collection response ({e}); returning no events")
            return []
        if not items:
            self.log("No upcoming items in the collection")
            return []

        now = datetime.now()
        events: List[Event] = []
        seen = set()
        for item in items:
            try:
                event = self._parse_item(item)
            except Exception as e:
                self.log(f"  x error parsing '{item.get('title')}': {e}")
                continue
            if not event:
                continue
            if (event.end_date or event.event_date) < now:
                continue
            if event.url in seen:
                continue
            seen.add(event.url)
            events.append(event)

        self.log(f"Scraped {len(events)} upcoming event(s) from {len(items)} item(s)")
        return events

    def _parse_item(self, item: dict) -> Optional[Event]:
        title = self.clean_text(html_lib.unescape(item.get('title') or ''))
        if not title:
            return None
        if self.SKIP_TITLE_RE and self.SKIP_TITLE_RE.search(title):
            self.log(f"  - skipping non-event '{title}'")
            return None

        start_ms = item.get('startDate')
        if not isinstance(start_ms, (int, float)):
            self.log(f"  - skipping undated item '{title}'")
            return None
        start = datetime.fromtimestamp(start_ms / 1000, LA_TZ)
        end_ms = item.get('endDate')
        end = (datetime.fromtimestamp(end_ms / 1000, LA_TZ)
               if isinstance(end_ms, (int, float)) else None)

        lines = self._excerpt_lines(item.get('excerpt') or '')
        if self.SHOW_TIME_RE:
            start = self._apply_show_time(start, ' '.join(lines)) or start
        if end is not None and end <= start:
            end = None

        full_url = item.get('fullUrl') or ''
        url = (self.normalize_url(full_url, self.COLLECTION_URL)
               if full_url else self.COLLECTION_URL)

        return self.create_event(
            title=title,
            description=self.clean_text(' '.join(lines)),
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            end_date=end,
            url=url,
            image_url=item.get('assetUrl') or '',
            category=self.CATEGORY,
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    def _excerpt_lines(self, excerpt_html: str) -> List[str]:
        soup = self.parse_html(excerpt_html)
        lines = [self.clean_text(p.get_text(' ', strip=True)) for p in soup.find_all(['p', 'li'])]
        lines = lines or [self.clean_text(soup.get_text(' ', strip=True))]
        return [ln for ln in lines if ln and not self._BOILERPLATE_RE.match(ln)]

    def _apply_show_time(self, start: datetime, text: str) -> Optional[datetime]:
        m = self.SHOW_TIME_RE.search(text)
        clock = self._CLOCK_RE.fullmatch(m.group(1).strip()) if m else None
        if not clock:
            return None
        hour = int(clock.group(1)) % 12 + (12 if clock.group(3).lower() == 'p' else 0)
        return start.replace(hour=hour, minute=int(clock.group(2) or 0),
                             second=0, microsecond=0)
