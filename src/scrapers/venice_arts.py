"""
Scraper for Venice Arts (photography and film education, Marina del Rey / Venice).
Source: https://www.venicearts.org/events

The events page is a Squarespace events collection, read from its
``?format=json`` feed (see SquarespaceEventsScraper). It often has nothing
upcoming, which returns no events. Items held at another place (partner
venues, cafes) are listed under that place's own name and address and kept only
if they fall inside the coverage area.
"""
import re

from .squarespace_events import SquarespaceEventsScraper


class VeniceArtsScraper(SquarespaceEventsScraper):
    """Scraper for Venice Arts events."""

    SOURCE_NAME = 'Venice Arts'
    COLLECTION_URL = 'https://www.venicearts.org/events'
    VENUE_NAME = 'Venice Arts'
    VENUE_ADDRESS = '13445 Beach Ave, Venice, CA 90292'
    VENUE_LAT = 33.9909428
    VENUE_LNG = -118.4456119
    CATEGORY = 'Art'

    HOME_VENUE_RE = re.compile(r'^\s*venice arts\b.*\b13445\b', re.I)
