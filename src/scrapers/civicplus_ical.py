"""
Shared scraper for city calendars published on CivicPlus (Beverly Hills,
Inglewood, Malibu).

CivicPlus exposes each calendar category as an iCalendar feed:
``<site>/common/modules/iCalendar/iCalendar.aspx?catID=<n>&feed=calendar``.
Each VEVENT carries SUMMARY, LOCATION (``<venue> - <street>  <city> CA <zip>``,
often wrapped in HTML), DTSTART/DTEND (America/Los_Angeles, or VALUE=DATE for
all-day items), a DESCRIPTION that ends with the event-page URL, and the event
id as UID. The feeds hold no recurrence rules: every occurrence is its own
entry, so each is listed as the source dates it.

Subclasses only name the site, the categories to read and the fallback venue.
Rules shared by all of them:
- all-day entries with no stated time are municipal holidays or closure
  notices, or one entry per day of a program (e.g. a reading club). Holidays
  and closures are dropped; a program's daily entries are folded into one
  event spanning its first to last upcoming day;
- all-day entries whose title states a time ("... - 11:00 AM") use that time;
- closures, online-only items and past events are dropped, and only the next
  HORIZON_DAYS are listed (the feeds run a year or more ahead);
- iCal parsing reuses AFdelaScraper's helpers (no icalendar package here).
"""
import html
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from .afdela import AFdelaScraper
from .base import BaseScraper
from src.data.models import Event

CLOSED_RE = re.compile(r'\b(closed|closure)\b', re.I)
ONLINE_RE = re.compile(r'\b(virtual|online|zoom|webinar)\b', re.I)
HOLIDAY_RE = re.compile(
    r"^(new year[’']?s?( day| eve( day)?)?|christmas( day| eve( day)?)?|independence day|thanksgiving( day)?|"
    r"day after thanksgiving|memorial day|labor day|veterans day|juneteenth|"
    r"martin luther king.*|presidents'? day|cesar chavez day|indigenous peoples'? day|"
    r"columbus day)\s*$", re.I)
TIME_RE = re.compile(r'(\d{1,2})(?::(\d{2}))?\s*([ap])\.?m\b', re.I)

_parse_ics = AFdelaScraper._parse_ics
_prop = AFdelaScraper._get
_unescape = AFdelaScraper._unescape


def _clock(match) -> Tuple[int, int]:
    hour = int(match.group(1)) % 12 + (12 if match.group(3).lower() == 'p' else 0)
    return hour, int(match.group(2) or 0)


class CivicPlusICalScraper(BaseScraper):
    """Base class: reads one or more CivicPlus iCalendar category feeds."""

    SOURCE_NAME = ''
    SITE_URL = ''                    # https://www.example.org
    CATEGORY_IDS: Tuple[int, ...] = ()
    DEFAULT_VENUE = ''               # when LOCATION names no venue
    DEFAULT_ADDRESS = ''             # when LOCATION has no street address
    # Inglewood titles read "Title — Branch — 11:00 AM"; keep only the title.
    STRIP_TITLE_SUFFIX = False
    HORIZON_DAYS = 120

    def __init__(self):
        super().__init__(self.SOURCE_NAME)
        self.base_url = self.SITE_URL

    def feed_url(self, cat_id: int) -> str:
        return f'{self.SITE_URL}/common/modules/iCalendar/iCalendar.aspx?catID={cat_id}&feed=calendar'

    def scrape(self) -> List[Event]:
        """Scrape upcoming events from every configured category feed."""
        self.log("Starting scrape...")
        events: List[Event] = []

        try:
            now = datetime.now()
            for cat_id in self.CATEGORY_IDS:
                text = self.fetch_page(self.feed_url(cat_id))
                if not text:
                    self.log(f"Failed to fetch category {cat_id} feed")
                    continue
                events.extend(self._events_from_feed(text, now))

            events.sort(key=lambda e: e.event_date)
            self.log(f"Successfully scraped {len(events)} events")
        except Exception as e:
            self.log(f"Error during scrape: {e}")

        return events

    # -- feed handling ------------------------------------------------------

    def _events_from_feed(self, text: str, now: datetime) -> List[Event]:
        today = datetime.combine(now.date(), datetime.min.time())
        horizon = today + timedelta(days=self.HORIZON_DAYS)
        events: List[Event] = []
        # (title, venue, address) -> all-day entries of one program
        daily: Dict[tuple, List[dict]] = {}
        dropped = 0

        for comp in _parse_ics(text):
            entry = self._entry(comp)
            if not entry:
                dropped += 1
                continue
            start, end = entry['start'], entry['end']
            undated_time = entry['all_day'] and not entry['timed_title']
            if (start < today) if undated_time else ((end or start) < now):
                continue
            if start >= horizon:
                continue
            if undated_time:
                key = (entry['title'], entry['venue'], entry['address'])
                daily.setdefault(key, []).append(entry)
                continue
            event = self._to_event(entry, start, end)
            if event:
                events.append(event)

        for entries in daily.values():
            entries.sort(key=lambda e: e['start'])
            first = entries[0]
            final = max((e['last_day'] or e['start']) for e in entries)
            span_end = final if final > first['start'] else None
            event = self._to_event(first, first['start'], span_end)
            if event:
                events.append(event)

        self.log(f"Feed read: {len(events)} events kept, {dropped} entries dropped (closures, holidays, online, undated)")
        return events

    def _entry(self, comp: Dict[str, str]) -> Optional[dict]:
        """Normalise one VEVENT, or None when it is not a listable event."""
        title = self.clean_text(html.unescape(_unescape(comp.get('SUMMARY', ''))))
        raw_start = _prop(comp, 'DTSTART')
        start = AFdelaScraper._parse_dt(raw_start)
        if not title or not start:
            return None
        end = AFdelaScraper._parse_dt(_prop(comp, 'DTEND'))
        all_day = 'T' not in (raw_start or '')

        full_title = title  # "New Year's Day — Inglewood Libraries Closed"
        timed_title = False
        if self.STRIP_TITLE_SUFFIX and ' — ' in title:
            parts = [p.strip() for p in title.split(' — ')]
            title = parts[0]
            times = list(TIME_RE.finditer(parts[-1])) if len(parts) > 1 else []
            if all_day and times:
                hour, minute = _clock(times[0])
                start = start.replace(hour=hour, minute=minute)
                end = None
                if len(times) > 1:
                    end_hour, end_minute = _clock(times[1])
                    end = start.replace(hour=end_hour, minute=end_minute)
                timed_title = True
        last_day = None
        if all_day and not timed_title:
            # An all-day DTEND is exclusive: the entry's last day is the day before.
            last_day = (end - timedelta(days=1)) if end and end > start else start
            end = None  # the span is built later from last_day
        elif end and end <= start:
            end = None

        venue, address = self._location(_unescape(comp.get('LOCATION', '')))
        online = ONLINE_RE.search(full_title) or ONLINE_RE.search(venue)
        holiday = all_day and HOLIDAY_RE.match(title) and (
            not (venue or address) or CLOSED_RE.search(full_title))
        if CLOSED_RE.search(full_title) or online or holiday:
            self.log(f"Skipping closure/holiday/online entry: {title}")
            return None

        uid = comp.get('UID', '').strip()
        if not uid:
            return None
        return {
            'title': title, 'start': start, 'end': end, 'all_day': all_day, 'last_day': last_day,
            'timed_title': timed_title, 'venue': venue, 'address': address,
            'description': self._description(comp), 'uid': uid,
        }

    def _to_event(self, entry: dict, start: datetime, end: Optional[datetime]) -> Optional[Event]:
        return self.create_event(
            title=entry['title'],
            description=entry['description'],
            venue_name=entry['venue'] or self.DEFAULT_VENUE,
            address=entry['address'] or self.DEFAULT_ADDRESS,
            event_date=start,
            end_date=end,
            url=f"{self.SITE_URL}/calendar.aspx?EID={entry['uid']}",
        )

    # -- field parsing ------------------------------------------------------

    @staticmethod
    def _plain(markup: str) -> str:
        """Strip HTML tags and entities from a feed field."""
        text = re.sub(r'<[^>]*>', ' ', markup)
        return ' '.join(html.unescape(text).replace('\xa0', ' ').split())

    def _location(self, raw: str) -> Tuple[str, str]:
        """Split ``<venue> - <street>  <city> CA <zip>`` into (venue, address).

        The street and the city/state/zip are separated by two spaces in the
        feed; the address is rewritten with a comma between them so it geocodes.
        """
        # The separator is a lone hyphen between spaces; the feed's unfolding
        # trims it to the line start when the venue is blank.
        parts = re.split(r'(?:^|\s)-(?:\s+|$)', re.sub(r'<[^>]*>', '', raw).strip(), maxsplit=1)
        name, rest = (parts[0], parts[1]) if len(parts) == 2 else ('', parts[0])
        venue = self._plain(name)
        pieces = [self._plain(p) for p in re.split(r'\s{2,}', html.unescape(rest).replace('\xa0', ' ')) if p.strip()]
        return venue, ', '.join(pieces)

    def _description(self, comp: Dict[str, str]) -> str:
        text = self._plain(_unescape(comp.get('DESCRIPTION', '')).replace('\n', ' '))
        text = re.sub(r'https?://\S*calendar\.aspx\?EID=\d+', '', text)
        return text.strip()


class BeverlyHillsScraper(CivicPlusICalScraper):
    """City of Beverly Hills (category 14) and Beverly Hills Public Library (25)."""

    SOURCE_NAME = 'City of Beverly Hills'
    SITE_URL = 'https://www.beverlyhills.org'
    CATEGORY_IDS = (14, 25)
    DEFAULT_VENUE = 'City of Beverly Hills'
    DEFAULT_ADDRESS = 'Beverly Hills, CA 90210'


class InglewoodScraper(CivicPlusICalScraper):
    """City of Inglewood and Inglewood Public Libraries (category 23)."""

    SOURCE_NAME = 'City of Inglewood'
    SITE_URL = 'https://www.cityofinglewood.org'
    CATEGORY_IDS = (23,)
    DEFAULT_VENUE = 'Inglewood Public Libraries'
    DEFAULT_ADDRESS = 'Inglewood, CA 90301'
    STRIP_TITLE_SUFFIX = True


class MalibuScraper(CivicPlusICalScraper):
    """City of Malibu special events only (category 43).

    Category 28 (recreation programs, ~550 classes) is deliberately not read:
    classes are not events for this site.
    """

    SOURCE_NAME = 'City of Malibu'
    SITE_URL = 'https://www.malibucity.org'
    CATEGORY_IDS = (43,)
    DEFAULT_VENUE = 'City of Malibu'
    DEFAULT_ADDRESS = 'Malibu, CA 90265'
