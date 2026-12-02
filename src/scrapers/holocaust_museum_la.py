"""
Scraper for Holocaust Museum LA (Fairfax, at The Grove).
Source: https://www.holocaustmuseumla.org/upcoming

The museum's calendar is a Wix Events list, so the shared Wix parser does the
work; this subclass supplies the venue and the one URL difference: event pages
live under ``/event-details/<slug>``, not ``/events/<slug>``. Some events are
held in the Goldrich Cultural Center at the same address, which the widget
data already carries with coordinates.

No category is forced: create_event classifies talks, screenings and
performances itself, the way the other museum scrapers do.
"""
from .wix_events import WixEventsScraper


class HolocaustMuseumLAScraper(WixEventsScraper):
    """Holocaust Museum LA, via its Wix Events list."""

    BASE_URL = 'https://www.holocaustmuseumla.org'
    LISTING_URL = 'https://www.holocaustmuseumla.org/upcoming'
    EVENT_PATH = '/event-details'
    SITEMAP_URL = 'https://www.holocaustmuseumla.org/event-pages-sitemap.xml'

    VENUE_NAME = 'Holocaust Museum LA'
    VENUE_ADDRESS = '100 The Grove Dr, Los Angeles, CA 90036'
    VENUE_LAT = 34.0746644
    VENUE_LNG = -118.3553872
    CATEGORY = ''

    def __init__(self):
        super().__init__('Holocaust Museum LA')
