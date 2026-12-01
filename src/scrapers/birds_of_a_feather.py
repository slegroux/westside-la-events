"""
Scraper for Birds of a Feather Jazz Lounge (Downtown LA).
Source: https://www.birdsofafeatherjazzlounge.com/home

A 40-seat jazz room behind Au Lac at 710 W 1st St. The calendar is a Wix Events
list on the site's ``/home`` page, so the shared WixEventsScraper reads it. Two
quirks of this install:

  * The venue's Wix location record carries San Francisco coordinates (the
    address text is right), so the embedded coordinates are ignored and the
    fixed venue coordinates are used.
  * Events are registered externally (Wix registration type 3), where Wix
    reports ``soldOut: true`` for every event; the base class ignores the flag
    in that case, so prices stay unknown rather than "Sold out".

Outside the Westside box, so REGION = 'beyond' (validated against LA County).
"""
from .wix_events import WixEventsScraper


class BirdsOfAFeatherScraper(WixEventsScraper):
    """Birds of a Feather Jazz Lounge, a jazz club in Downtown LA."""

    REGION = 'beyond'

    BASE_URL = 'https://www.birdsofafeatherjazzlounge.com'
    LISTING_URL = 'https://www.birdsofafeatherjazzlounge.com/home'
    EVENT_PATH = '/event-details'
    SITEMAP_URL = 'https://www.birdsofafeatherjazzlounge.com/event-pages-sitemap.xml'
    VENUE_NAME = 'Birds of a Feather Jazz Lounge'
    VENUE_ADDRESS = '710 W 1st St, Los Angeles, CA 90012'
    VENUE_LAT = 34.0564534
    VENUE_LNG = -118.2500956
    CATEGORY = 'Music'

    def __init__(self):
        super().__init__('Birds of a Feather Jazz Lounge')

    def _record_from_embedded(self, raw: dict):
        rec = super()._record_from_embedded(raw)
        if rec:
            # The Wix location pin is in San Francisco; use the fixed venue.
            rec['lat'] = rec['lng'] = None
            rec['venue'] = self.VENUE_NAME
            rec['address'] = self.VENUE_ADDRESS
        return rec
