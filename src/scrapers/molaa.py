"""
Scraper for the Museum of Latin American Art (MOLAA, Long Beach).
Source: https://molaa.org/events

The events page is a Squarespace events collection, read from its
``?format=json`` feed (see SquarespaceEventsScraper). Long Beach is outside the
Westside, so events go to the "beyond" region.

``www.molaa.org`` 301-redirects to the bare domain, so the collection URL uses
the bare domain directly. Items tagged "Members only event" (the members' book
club) are not open to the public and are dropped. Category is left to the
shared classifier: the feed's own categories ("Free", "Onsite", "Events") are
not event types.
"""
import re

from .squarespace_events import SquarespaceEventsScraper


class MOLAAScraper(SquarespaceEventsScraper):
    """Scraper for MOLAA events."""

    REGION = 'beyond'

    SOURCE_NAME = 'MOLAA'
    COLLECTION_URL = 'https://molaa.org/events'
    VENUE_NAME = 'Museum of Latin American Art'
    VENUE_ADDRESS = '628 Alamitos Ave, Long Beach, CA 90802'
    VENUE_LAT = 33.774257
    VENUE_LNG = -118.1803963

    _MEMBERS_ONLY_RE = re.compile(r'members?[\s-]*only', re.I)

    def _parse_item(self, item: dict):
        labels = ' '.join(str(c) for c in (item.get('categories') or []))
        if self._MEMBERS_ONLY_RE.search(labels):
            self.log(f"  - skipping members-only item '{item.get('title')}'")
            return None
        return super()._parse_item(item)
