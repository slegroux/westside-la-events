"""
Scraper for Heal the Bay (Santa Monica Pier Aquarium and beach programs).
Source: https://healthebay.org/events/

Heal the Bay runs The Events Calendar, so the shared Tribe parser reads its
REST API. What this subclass adds:

* Online-only items (webinars, virtual press conferences) are dropped: they are
  tagged "Virtual Event" and carry no venue.
* An event with no venue record cannot be placed, so it is dropped rather than
  pinned to the aquarium.
* The aquarium's coordinates are pinned. Events held elsewhere (beach
  cleanups, for example) keep the venue the API gives and are geocoded off
  its address; create_event's geo filter then keeps the Westside ones.
"""
from typing import Any, Dict, Optional

from .tribe_events import TribeEventsScraper


class HealTheBayScraper(TribeEventsScraper):
    """Heal the Bay events, via the Tribe REST API."""

    SOURCE_NAME = 'Heal the Bay'
    BASE_URL = 'https://healthebay.org'
    EVENTS_URL = 'https://healthebay.org/events/'

    VENUE_OVERRIDES = (
        ('aquarium', '1600 Ocean Front Walk, Santa Monica, CA 90401', 34.010345, -118.4960034),
    )

    # Empty: create_event classifies from the title and description.
    DEFAULT_CATEGORY = ''

    def _skip_reason(self, raw: Dict[str, Any], title: str,
                     venue_name: str) -> Optional[str]:
        # Webinars carry no venue; a "Virtual" tag on an event with a real venue
        # is a hybrid, which is in person too.
        if not venue_name:
            return 'online-only' if 'virtual' in self._category_names(raw) else 'no venue'
        return None
