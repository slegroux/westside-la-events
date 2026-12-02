"""
Scraper for RUNWAY Playa Vista (open-air shopping and dining centre).
Source: https://www.runwayplayavista.com/events2

The events page is a Squarespace events collection (``/events2``; the page at
``/events`` is a summary block over it), read from its ``?format=json`` feed
(see SquarespaceEventsScraper). The site's time zone is Los Angeles, so a
single-day item's stored time is its real time. Items are seasonal: night
markets, Santa photos, carols and drives.

A run that spans several days is stored date-only (its stored clock is the
first day's start, not a schedule, and one drive is stored at 10 PM). A run with
no description at all is an image-only promotion and is dropped, with a log line.
"""
import re
from datetime import datetime

from .base import LA_TZ
from .family_common import retimed, span
from .squarespace_events import SquarespaceEventsScraper


class RunwayPlayaVistaScraper(SquarespaceEventsScraper):
    """Scraper for RUNWAY Playa Vista events."""

    SOURCE_NAME = 'RUNWAY Playa Vista'
    COLLECTION_URL = 'https://www.runwayplayavista.com/events2'
    VENUE_NAME = 'RUNWAY Playa Vista'
    VENUE_ADDRESS = '12775 Millennium Dr, Playa Vista, CA 90094'
    VENUE_LAT = 33.9761
    VENUE_LNG = -118.4168

    # Santa, carols, Hanukkah, toy drives and makers' markets: holiday family
    # programming that the shared classifier files under Theater and Music.
    CATEGORY = 'Family'

    # Excerpts are empty on this site; the description is the item's body.
    MAX_DESCRIPTION = 500

    def _parse_item(self, item: dict):
        start_ms, end_ms = item.get('startDate'), item.get('endDate')
        if not isinstance(start_ms, (int, float)) or not isinstance(end_ms, (int, float)):
            return super()._parse_item(item)  # reports it as undated
        start = datetime.fromtimestamp(start_ms / 1000, LA_TZ).replace(tzinfo=None)
        end = datetime.fromtimestamp(end_ms / 1000, LA_TZ).replace(tzinfo=None)
        body = self.clean_text(re.sub(r'<[^>]+>', ' ', item.get('body') or ''))
        body = re.sub(r'\s+([.,;:!?])', r'\1', body)  # "latkes ." left by an inline tag
        if end.date() > start.date():
            if not body:
                self.log(f"  - skipping '{item.get('title')}': a multi-day run with no description")
                return None
            start, end = span(start.date(), end.date())
            item = retimed(item, start, end)
        if body:
            item = {**item, 'excerpt': f"<p>{self._shorten(body)}</p>"}
        return super()._parse_item(item)

    def _shorten(self, text: str) -> str:
        if len(text) <= self.MAX_DESCRIPTION:
            return text
        return text[:self.MAX_DESCRIPTION].rsplit(' ', 1)[0] + '...'
