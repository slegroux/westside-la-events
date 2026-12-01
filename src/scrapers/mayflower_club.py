"""
Scraper for The Mayflower Club (North Hollywood), big band and trad jazz nights.
Source: https://mayflowerclub.com/

The home page's events calendar publishes one schema.org Event JSON-LD block per
occurrence, but the club hosts private parties, classes and meetings as well, so
only jazz-family items are kept: an event stays when its title or description
matches ``JAZZ_RE`` (big band, BBF = Big Band Friday, jazz, swing, dixieland) and no ``NOT_MUSIC_RE``
word (class, lesson, workshop, rehearsal) says it is instruction. The kept and
dropped counts are logged on every run.

Quirks of the JSON-LD:

  * Dates are not zero-padded and carry a bare offset: ``2026-12-2T19:30-8:00``.
    They are parsed leniently and the offset is kept (create_event converts to
    LA-local). A date with no time (``2027-1-1``) is skipped: no time is invented.
  * Recurring items reuse one permalink with a ``/var/ri-N.l-L1`` suffix per
    occurrence. The suffix is stripped and each occurrence gets a
    ``#<iso-minute>`` fragment so they stay distinct.
  * The end time is sometimes before the start; it is ignored then.

North Hollywood is outside the Westside box, so REGION = 'beyond'.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from .base import LA_TZ, BaseScraper, normalize_event_datetime
from src.data.models import Event


_LD_JSON = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
_LENIENT_DATETIME = re.compile(
    r'^(\d{4})-(\d{1,2})-(\d{1,2})'
    r'(?:T(\d{1,2}):(\d{2})(?::\d{2})?(?:(Z)|([+-])(\d{1,2}):?(\d{2}))?)?$'
)


def parse_lenient_datetime(value: Optional[str]) -> Optional[datetime]:
    """Parse ``2026-12-2T19:30-8:00`` (non-padded, bare offset) to an aware datetime.

    Returns None for a date with no time or for anything unparseable. A time
    without an offset comes back naive (already LA-local).
    """
    m = _LENIENT_DATETIME.match((value or '').strip())
    if not m or m.group(4) is None:
        return None
    year, month, day, hour, minute = (int(m.group(i)) for i in (1, 2, 3, 4, 5))
    tz = None
    if m.group(6):
        tz = timezone.utc
    elif m.group(7):
        delta = timedelta(hours=int(m.group(8)), minutes=int(m.group(9)))
        tz = timezone(delta if m.group(7) == '+' else -delta)
    try:
        return datetime(year, month, day, hour, minute, tzinfo=tz)
    except ValueError:
        return None


class MayflowerClubScraper(BaseScraper):
    """Big band and jazz events at The Mayflower Club (home-page JSON-LD)."""

    REGION = 'beyond'

    BASE_URL = 'https://mayflowerclub.com/'
    VENUE_NAME = 'The Mayflower Club'
    VENUE_ADDRESS = '11110 Victory Blvd, North Hollywood, CA 91606'
    VENUE_LAT = 34.186605
    VENUE_LNG = -118.372467

    JAZZ_RE = re.compile(r'\b(big band|bbf|jazz|swing|dixieland)\b', re.IGNORECASE)
    NOT_MUSIC_RE = re.compile(r'\b(class|lesson|workshop|rehearsal)\b', re.IGNORECASE)

    def __init__(self):
        super().__init__('The Mayflower Club')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of The Mayflower Club...")
        html = self.fetch_page(self.BASE_URL)
        if not html:
            self.log("Failed to fetch the home page")
            return []

        events: List[Event] = []
        seen = set()
        kept = dropped = 0
        for node in self._event_nodes(html):
            title = self.clean_text(node.get('name'))
            description = self.clean_text(node.get('description'))
            if not title:
                continue
            text = f'{title} {description}'
            if not self.JAZZ_RE.search(text) or self.NOT_MUSIC_RE.search(text):
                dropped += 1
                continue
            kept += 1

            if str(node.get('eventStatus', '')).endswith('EventCancelled'):
                self.log(f"  - cancelled, skipping: {title}")
                continue
            start = parse_lenient_datetime(node.get('startDate'))
            if not start:
                self.log(f"  - no usable start time, skipping: {title} ({node.get('startDate')!r})")
                continue
            end = parse_lenient_datetime(node.get('endDate'))
            if end and end <= start:
                end = None
            local_now = datetime.now(LA_TZ).replace(tzinfo=None)
            if (normalize_event_datetime(end) or normalize_event_datetime(start)) < local_now:
                continue

            url = re.sub(r'/var/[^/]*$', '/', node.get('url') or self.BASE_URL)
            url = f'{url}#{start:%Y-%m-%dT%H:%M}'
            if url in seen:
                continue
            seen.add(url)

            event = self.create_event(
                title=title,
                description='' if description.lower() == title.lower() else description,
                venue_name=self.VENUE_NAME,
                address=self.VENUE_ADDRESS,
                event_date=start,
                end_date=end,
                url=url,
                image_url=node.get('image') if isinstance(node.get('image'), str) else '',
                category='Music',
                latitude=self.VENUE_LAT,
                longitude=self.VENUE_LNG,
            )
            if event:
                events.append(event)

        self.log(f"Jazz filter: kept {kept}, dropped {dropped} non-jazz event(s)")
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _event_nodes(self, html: str) -> List[dict]:
        nodes = []
        for block in _LD_JSON.findall(html):
            try:
                data = json.loads(block)
            except json.JSONDecodeError:
                continue
            for item in data if isinstance(data, list) else [data]:
                if isinstance(item, dict) and item.get('@type') == 'Event':
                    nodes.append(item)
        return nodes
