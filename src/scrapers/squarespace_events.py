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
from .weekly import la_now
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

    # For an organisation whose events happen at several places. Each item
    # carries a ``location`` (addressTitle / addressLine1 / addressLine2). When
    # this is set, an item whose "<addressTitle> <addressLine1>" does NOT match
    # it is held at another place: it is listed under that place's own name and street
    # address, with no coordinates (so they are geocoded), and an item with no
    # street address is skipped. Squarespace pins every item's map marker to
    # the same default point, so its coordinates are never trusted for those.
    # Left unset, every item uses the venue constants above.
    HOME_VENUE_RE: Optional[re.Pattern] = None

    # Squarespace's own start time is often the doors time. When set, the first
    # match in the excerpt text (group 1 = a clock time such as "7:30pm")
    # replaces the start's time of day, on the same LA date.
    SHOW_TIME_RE: Optional[re.Pattern] = None
    # Used only when SHOW_TIME_RE finds nothing, and never to move the start
    # earlier: a doors time is not a show time.
    DOORS_TIME_RE: Optional[re.Pattern] = None

    # Excerpt lines that are calls to action, not description.
    _BOILERPLATE_RE = re.compile(r'^(reserve now|buy tickets?|here\.?)$', re.I)
    _CLOCK_RE = re.compile(r'(\d{1,2})(?::(\d{2}))?\s*([ap])m', re.I)
    # An excerpt line that is only times: "6:30pm & 9pm" (unlabelled shows).
    _TIMES_ONLY_RE = re.compile(
        r'^\s*(\d{1,2}(?::\d{2})?\s*[ap]m)(?:\s*(?:&|and|,|/|-)\s*\d{1,2}(?::\d{2})?\s*[ap]m)*\s*$',
        re.I)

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

        now = la_now()
        events: List[Event] = []
        seen = set()
        for item in items:
            try:
                event = self._parse_item(item)
            except Exception as e:
                title = item.get('title') if isinstance(item, dict) else item
                self.log(f"  x error parsing '{title}': {e}")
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
        # Whole minutes: Squarespace's epoch milliseconds carry noise.
        start = datetime.fromtimestamp(start_ms / 1000, LA_TZ).replace(second=0, microsecond=0)
        end_ms = item.get('endDate')
        end = (datetime.fromtimestamp(end_ms / 1000, LA_TZ).replace(second=0, microsecond=0)
               if isinstance(end_ms, (int, float)) else None)

        lines = self._excerpt_lines(item.get('excerpt') or '')
        if self.SHOW_TIME_RE:
            start = self._apply_show_time(start, lines)
        if end is not None and end <= start:
            end = None

        venue = self._item_venue(item)
        if venue is None:
            self.log(f"  - skipping '{title}': held elsewhere with no street address")
            return None
        venue_name, address, latitude, longitude = venue

        full_url = item.get('fullUrl') or ''
        url = (self.normalize_url(full_url, self.COLLECTION_URL)
               if full_url else self.COLLECTION_URL)

        return self.create_event(
            title=title,
            description=self.clean_text(' '.join(lines)),
            venue_name=venue_name,
            address=address,
            event_date=start,
            end_date=end,
            url=url,
            image_url=item.get('assetUrl') or '',
            category=self.CATEGORY,
            latitude=latitude,
            longitude=longitude,
        )

    def _item_venue(self, item: dict):
        """(venue_name, address, lat, lng) for an item, or None to skip it."""
        home = (self.VENUE_NAME, self.VENUE_ADDRESS, self.VENUE_LAT, self.VENUE_LNG)
        if not self.HOME_VENUE_RE:
            return home
        loc = item.get('location') if isinstance(item.get('location'), dict) else {}
        place = self.clean_text(html_lib.unescape(loc.get('addressTitle') or ''))
        street = self.clean_text(loc.get('addressLine1') or '')
        if not place or self.HOME_VENUE_RE.search(f'{place} {street}'):
            return home
        if not street:
            return None
        city = self.clean_text(loc.get('addressLine2') or '')
        return place, ', '.join(part for part in (street, city) if part), None, None

    def _excerpt_lines(self, excerpt_html: str) -> List[str]:
        soup = self.parse_html(excerpt_html)
        lines = [self.clean_text(p.get_text(' ', strip=True)) for p in soup.find_all(['p', 'li'])]
        lines = lines or [self.clean_text(soup.get_text(' ', strip=True))]
        return [ln for ln in lines if ln and not self._BOILERPLATE_RE.match(ln)]

    def _clock_on(self, start: datetime, clock_text: str) -> Optional[datetime]:
        clock = self._CLOCK_RE.fullmatch(clock_text.strip())
        if not clock:
            return None
        hour = int(clock.group(1)) % 12 + (12 if clock.group(3).lower() == 'p' else 0)
        try:
            return start.replace(hour=hour, minute=int(clock.group(2) or 0))
        except ValueError:
            return None

    def _apply_show_time(self, start: datetime, lines: List[str]) -> datetime:
        """Start moved to the excerpt's stated show time, same LA date.

        A labelled show time wins. Failing that, a line that is only unlabelled
        times ("6:30pm & 9pm") or a doors time may move the start later, never
        earlier (the Squarespace start is already at least the doors time).
        """
        text = ' '.join(lines)
        m = self.SHOW_TIME_RE.search(text)
        shown = self._clock_on(start, m.group(1)) if m else None
        if shown:
            return shown
        fallbacks = []
        for line in lines:
            m = self._TIMES_ONLY_RE.match(line)
            if m:
                fallbacks.append(m.group(1))
                break
        if self.DOORS_TIME_RE:
            m = self.DOORS_TIME_RE.search(text)
            if m:
                fallbacks.append(m.group(1))
        for clock_text in fallbacks:
            moved = self._clock_on(start, clock_text)
            if moved and moved > start:
                return moved
        return start
