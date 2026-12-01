"""
Scraper for the Cicada Club (Downtown LA), a swing and jazz supper club.
Source: https://www.cicadarestaurant.com/calendar

A Wix site whose calendar is a repeater over the ``CicadaEvents`` CMS
collection. Wix server-renders that collection into the page as JSON::

    "recordsByCollectionId":{"CicadaEvents":{"<uuid>":{
        "title", "eventSubTittle" (sic), "date": "2026-12-04",
        "showTime": "20:00:00.000", "doorsOpenTime": "18:30:00.000",
        "description", "ticketsInfo", "_publishStatus"}, ...}}

The date and times are LA wall-clock values (no zone), so a plain GET is
enough: no browser and no time-zone conversion. (The *rendered text* in the
server HTML is shifted eight hours, and only the browser corrects it, which
is why the JSON is read instead of the text.)

Times are never invented: showTime is the event time; if only doors is given,
doors is used and the description says so; with neither, the item is skipped.
The subtitle is the record's own ``eventSubTittle`` field and is appended to
the title when present. Past items are dropped. Outside the Westside box:
REGION = 'beyond'.
"""
import json
import re
from datetime import datetime
from typing import List, Optional

from .base import LA_TZ, BaseScraper
from src.data.models import Event


_RECORDS = '"recordsByCollectionId":{"CicadaEvents":'
_DOLLARS = re.compile(r'\$\s?(\d+(?:\.\d{1,2})?)')


class CicadaClubScraper(BaseScraper):
    """Shows at the Cicada Club, read from the calendar page's embedded CMS records."""

    REGION = 'beyond'

    BASE_URL = 'https://www.cicadarestaurant.com'
    CALENDAR_URL = 'https://www.cicadarestaurant.com/calendar'
    VENUE_NAME = 'Cicada Club'
    VENUE_ADDRESS = '617 S Olive St, Los Angeles, CA 90014'
    VENUE_LAT = 34.0478442
    VENUE_LNG = -118.2549032

    def __init__(self):
        super().__init__('Cicada Club')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Cicada Club...")
        html = self.fetch_page(self.CALENDAR_URL)
        if not html:
            self.log("Failed to fetch the calendar page")
            return []

        events: List[Event] = []
        for record in self._records(html):
            try:
                event = self._parse_record(record)
            except Exception as e:
                self.log(f"  x error parsing record {record.get('title')!r}: {e}")
                continue
            if event:
                events.append(event)

        if not events:
            self.log("No upcoming shows found on the calendar page")
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _records(self, html: str) -> List[dict]:
        """The CicadaEvents CMS records embedded in the page, in date order."""
        i = html.find(_RECORDS)
        if i < 0:
            self.log("Embedded CicadaEvents records not found")
            return []
        try:
            data, _ = json.JSONDecoder().raw_decode(html, i + len(_RECORDS))
        except json.JSONDecodeError as e:
            self.log(f"Failed to parse embedded CicadaEvents JSON: {e}")
            return []
        records = [r for r in data.values() if isinstance(r, dict)] if isinstance(data, dict) else []
        return sorted(records, key=lambda r: str(r.get('date') or ''))

    def _parse_record(self, record: dict) -> Optional[Event]:
        title = self.clean_text(record.get('title'))
        if not title or record.get('_publishStatus', 'PUBLISHED') != 'PUBLISHED':
            return None
        try:
            day = datetime.strptime(str(record.get('date') or '')[:10], '%Y-%m-%d')
        except ValueError:
            self.log(f"  - no usable date, skipping: {title}")
            return None

        show = self._clock(record.get('showTime'))
        doors = self._clock(record.get('doorsOpenTime'))
        start_clock = show or doors
        if not start_clock:
            self.log(f"  - no time given, skipping: {title} on {day:%Y-%m-%d}")
            return None
        start = day.replace(hour=start_clock[0], minute=start_clock[1])
        if start < datetime.now(LA_TZ).replace(tzinfo=None):
            return None

        subtitle = self.clean_text(str(record.get('eventSubTittle') or '').replace('\u200b', ' '))
        if subtitle:
            title = f'{title} {subtitle}'

        description = self.clean_text(record.get('description'))
        if not show:
            note = f"Doors open at {doors[2]}; showtime not listed."
            description = f'{description} {note}'.strip()

        price_text = ' '.join(str(record.get('ticketsInfo') or '').split())
        amounts = [float(a) for a in _DOLLARS.findall(price_text)]
        price_note = price_text.split(' Diners,')[0][:120].strip() if amounts else ''

        return self.create_event(
            title=title,
            description=description,
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            url=f'{self.CALENDAR_URL}#{start:%Y-%m-%dT%H:%M}',
            category='Music',
            price=min(amounts) if amounts else None,
            price_note=price_note,
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    @staticmethod
    def _clock(value):
        """'20:00:00.000' -> (20, 0, '8:00 PM'); None when absent or malformed."""
        m = re.match(r'(\d{1,2}):(\d{2})', str(value or ''))
        if not m or int(m.group(1)) > 23:
            return None
        hour, minute = int(m.group(1)), int(m.group(2))
        return hour, minute, f'{hour % 12 or 12}:{minute:02d} {"PM" if hour >= 12 else "AM"}'
