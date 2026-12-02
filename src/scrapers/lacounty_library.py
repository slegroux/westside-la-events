"""
Scraper for LA County Library programs at the Westside-area branches.
Source: https://visit.lacountylibrary.org/events

The library's calendar runs on Communico. The events page loads its list from
the site's own unauthenticated JSON endpoint (``/eeventcaldata``, no key, token
or cookie), which returns every branch's programs for a window of days in one
response (~3 MB for 30 days, countywide). We call it once and keep the branches
listed in BRANCHES.

All six branches resolve to the Westside tab under the pipeline's own location
check (``validate_event_location``): West Hollywood, Culver City, Malibu and
Topanga are inside the coverage boxes, View Park's coordinates are inside the
box, and Lennox sits just under the south edge but matches by address (ZIP
90304). One source therefore carries every branch's own venue and coordinates;
tests/unit/test_lacounty_library_scraper.py pins that rule per branch, so a
branch that ever stops passing it has to move to a ``REGION = 'beyond'``
subclass instead of silently dropping its events.
"""
import html
import json
import re
from datetime import datetime
from typing import Dict, List, Optional
from urllib.parse import quote, urlencode

from .base import BaseScraper
from src.data.models import Event

# Communico `location` value -> (street address, latitude, longitude).
# Coordinates were checked once against each street address.
BRANCHES: Dict[str, tuple] = {
    'West Hollywood Library': ('625 N San Vicente Blvd, West Hollywood, CA 90069', 34.0818438, -118.3837882),
    'Culver City Julian Dixon Library': ('4975 Overland Ave, Culver City, CA 90230', 34.0068576, -118.3960141),
    'Malibu Library': ('23519 W Civic Center Way, Malibu, CA 90265', 34.0372061, -118.6882107),
    'Topanga Library': ('122 N Topanga Canyon Blvd, Topanga, CA 90290', 34.0899431, -118.6034845),
    'Lennox Library': ('4359 Lennox Blvd, Lennox, CA 90304', 33.9383472, -118.3520196),
    'View Park Bebe Moore Campbell Library': ('3854 W 54th St, Los Angeles, CA 90043', 33.992973, -118.3411145),
}

CLOSED_RE = re.compile(r'\b(closed|closure)\b', re.I)


class LACountyLibraryScraper(BaseScraper):
    """Scraper for LA County Library programs at the Westside-area branches."""

    BASE_URL = 'https://visit.lacountylibrary.org'
    DAYS = 30
    IMAGE_BASE = 'https://static.libnet.info/images/events/lacountylibrary/'

    def __init__(self):
        super().__init__('LA County Library')
        self.base_url = self.BASE_URL

    def _calendar_url(self, today: datetime) -> str:
        req = {
            'private': False,
            'date': today.strftime('%Y-%m-%d'),
            'days': self.DAYS,
            'locations': [],
            'ages': [],
            'types': [],
        }
        query = urlencode({'event_type': 0, 'req': json.dumps(req, separators=(',', ':'))})
        return f'{self.BASE_URL}/eeventcaldata?{query}'

    def scrape(self) -> List[Event]:
        """Scrape the next 30 days of programs at the configured branches."""
        self.log("Starting scrape...")
        events: List[Event] = []

        try:
            now = datetime.now()
            rows = self.fetch_json(self._calendar_url(now), method='GET')
            if not isinstance(rows, list):
                self.log("Calendar endpoint returned no event list")
                return events

            kept = skipped_branch = dropped = 0
            for row in rows:
                if row.get('location') not in BRANCHES:
                    skipped_branch += 1
                    continue
                event = self._build_event(row, now)
                if event:
                    events.append(event)
                    kept += 1
                else:
                    dropped += 1

            events.sort(key=lambda e: e.event_date)
            self.log(
                f"{len(rows)} programs countywide: {kept} kept at Westside-area branches, "
                f"{dropped} dropped (closed/cancelled/past/undated), {skipped_branch} at other branches"
            )
        except Exception as e:
            self.log(f"Error during scrape: {e}")

        return events

    def _build_event(self, row: dict, now: datetime) -> Optional[Event]:
        title = self.clean_text(html.unescape(row.get('title') or ''))
        if not title:
            return None
        if CLOSED_RE.search(title):
            self.log(f"Skipping closure notice: {title}")
            return None
        # `changed` is set (1, 3) on cancelled and rescheduled programs; a
        # rescheduled one is re-listed under `new_event_id`.
        if row.get('changed') not in (None, '', '0'):
            self.log(f"Skipping changed/cancelled program: {title}")
            return None

        start = self._parse_dt(row.get('event_start'))
        if not start:
            self.log(f"Skipping '{title}': no start time")
            return None
        end = self._parse_dt(row.get('event_end'))
        if end and end <= start:
            end = None
        if (end or start) < now:
            return None

        address, lat, lng = BRANCHES[row['location']]
        description = self.clean_text(html.unescape(row.get('description') or ''))
        image = row.get('image') or ''

        return self.create_event(
            title=title,
            description=description,
            venue_name=row['location'],
            address=address,
            event_date=start,
            end_date=end,
            url=row.get('url') or '',
            image_url=f'{self.IMAGE_BASE}{quote(image)}' if image else '',
            is_free=str(row.get('registration_cost')) == '0',
            latitude=lat,
            longitude=lng,
        )

    @staticmethod
    def _parse_dt(value: Optional[str]) -> Optional[datetime]:
        """Communico stamps are naive LA-local ``YYYY-MM-DD HH:MM:SS``."""
        try:
            return datetime.strptime(value, '%Y-%m-%d %H:%M:%S')
        except (TypeError, ValueError):
            return None
