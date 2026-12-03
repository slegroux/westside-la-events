"""
Scraper for Santa Monica Place (open-air shopping centre, downtown Santa Monica).
Source: https://www.santamonicaplace.com/events

The events page is a Squarespace events collection, read from its
``?format=json`` feed (see SquarespaceEventsScraper). The programme is holiday
and family entertainment on Center Plaza: Santa photos, carolers, dance.

The site's Squarespace time zone is set to America/Chicago, so every stored
start/end is two hours earlier than the time the listing prints ("9:30 - 10:30
a.m." is stored as 7:30). The clock is therefore read from the first line of
each item's excerpt ("December 6th | 9:30 - 10:30 a.m."), on the stored LA
date. A run ("November 20th - December 24th | Hours vary") has no clock and is
stored date-only.
"""
from datetime import datetime

from .base import LA_TZ
from .family_common import retimed, span
from .museum_common import parse_times
from .squarespace_events import SquarespaceEventsScraper


class SantaMonicaPlaceScraper(SquarespaceEventsScraper):
    """Scraper for Santa Monica Place events."""

    SOURCE_NAME = 'Santa Monica Place'
    COLLECTION_URL = 'https://www.santamonicaplace.com/events'
    VENUE_NAME = 'Santa Monica Place'
    VENUE_ADDRESS = '395 Santa Monica Pl, Santa Monica, CA 90401'
    VENUE_LAT = 34.0147
    VENUE_LNG = -118.4948

    # Santa photos, carolers and dance shows on the plaza: family programming
    # that the shared classifier files under Film, Theater and Other.
    CATEGORY = 'Family'

    def _parse_item(self, item: dict):
        return super()._parse_item(self._with_stated_times(item))

    def _with_stated_times(self, item: dict) -> dict:
        start_ms, end_ms = item.get('startDate'), item.get('endDate')
        if not isinstance(start_ms, (int, float)):
            return item
        start_day = self._la_day(start_ms)
        end_day = self._la_day(end_ms) if isinstance(end_ms, (int, float)) else None
        lines = self._excerpt_lines(item.get('excerpt') or '')
        start_clock, end_clock = parse_times(lines[0]) if lines else (None, None)
        start, end = span(start_day, end_day, start_clock, end_clock)
        return retimed(item, start, end)

    @staticmethod
    def _la_day(ms: float):
        return datetime.fromtimestamp(ms / 1000, LA_TZ).date()
