"""
Scraper for the MAK Center for Art and Architecture at the Schindler House
(West Hollywood). Source: https://www.makcenter.org/events

The events page is a Squarespace events collection, read from its
``?format=json`` feed (see SquarespaceEventsScraper). The MAK Center also
programs its other sites (Mackey Apartments, Fitzpatrick-Leland House, partner
venues); those are listed under their own name and address and kept only if
they fall inside the coverage area. Items with no street address are skipped.
Admission is not stated in the feed, so no price is set.
"""
import re

from .squarespace_events import SquarespaceEventsScraper


class MakCenterScraper(SquarespaceEventsScraper):
    """Scraper for MAK Center events."""

    SOURCE_NAME = 'MAK Center for Art and Architecture'
    COLLECTION_URL = 'https://www.makcenter.org/events'
    VENUE_NAME = 'MAK Center for Art and Architecture (Schindler House)'
    VENUE_ADDRESS = '835 N Kings Rd, West Hollywood, CA 90069'
    VENUE_LAT = 34.0864119
    VENUE_LNG = -118.3721517
    CATEGORY = 'Art'

    HOME_VENUE_RE = re.compile(r'schindler', re.I)
