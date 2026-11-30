"""
Scraper for SPARC (Social and Public Art Resource Center).
Source: https://sparcinla.org/calendar/

SPARC's calendar runs on WordPress + The Events Calendar, so the parsing is the
shared TribeEventsScraper. SPARC hosts events at two sites, and each event's
Tribe venue record picks one:

  * "SPARC at Bergamot Station" -- Unit B1, 2525 Michigan Ave, Santa Monica
  * "Social and Public Art Resource Center" -- the Venice HQ, 685 Venice Blvd

Both are pinned in VENUE_OVERRIDES so neither is left to the geocoder. The
calendar lists free community events (workshops, open houses, rituals); a free
event arrives with cost "Free", which the base class maps to is_free=True.
"""
from .tribe_events import TribeEventsScraper


class SparcScraper(TribeEventsScraper):
    """Scraper for SPARC events (Tribe Events REST API)."""

    SOURCE_NAME = 'SPARC'
    BASE_URL = 'https://sparcinla.org'
    EVENTS_URL = f'{BASE_URL}/calendar/'

    # Fallback when an event has no venue record: the Venice HQ.
    VENUE_NAME = 'SPARC (Social and Public Art Resource Center)'
    VENUE_ADDRESS = '685 Venice Blvd, Venice, CA 90291'
    VENUE_LAT = 33.9904838
    VENUE_LNG = -118.4593143

    VENUE_OVERRIDES = (
        ('bergamot', '2525 Michigan Ave Unit B1, Santa Monica, CA 90404',
         34.0283044, -118.4676682),
        ('social and public art', '685 Venice Blvd, Venice, CA 90291',
         33.9904838, -118.4593143),
    )

    DEFAULT_CATEGORY = 'Art'
    CATEGORY_RULES = (
        ('workshop', 'Education'),
        ('artist talk', 'Education'),
    )
