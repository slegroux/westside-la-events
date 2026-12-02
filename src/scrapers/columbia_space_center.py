"""
Scraper for the Columbia Memorial Space Center (Downey).
Source: https://www.columbiaspacescience.org/calendar

The calendar is a Squarespace events collection, read from its
``?format=json`` feed (see SquarespaceEventsScraper). Downey is outside the
Westside, so events go to the "beyond" region.

The same calendar lists the centre's closed days as items titled "Closed" or
"Early Closure"; those are not events and are dropped. The shared classifier files
its STEM programs under Wellness, so they are Education across the board.
"""
import re

from .squarespace_events import SquarespaceEventsScraper


class ColumbiaSpaceCenterScraper(SquarespaceEventsScraper):
    """Scraper for Columbia Memorial Space Center events."""

    REGION = 'beyond'

    SOURCE_NAME = 'Columbia Memorial Space Center'
    COLLECTION_URL = 'https://www.columbiaspacescience.org/calendar'
    VENUE_NAME = 'Columbia Memorial Space Center'
    VENUE_ADDRESS = '12400 Columbia Way, Downey, CA 90242'
    VENUE_LAT = 33.9198314
    VENUE_LNG = -118.1336569

    CATEGORY = 'Education'

    SKIP_TITLE_RE = re.compile(r'^\s*(?:early\s+)?(?:closed|closure)\b', re.I)
