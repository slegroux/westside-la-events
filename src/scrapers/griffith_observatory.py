"""
Scraper for Griffith Observatory (Los Feliz / Griffith Park).
Source: https://griffithobservatory.lacity.gov/events/

Events come from The Events Calendar REST API through the shared
TribeEventsScraper. The observatory is outside the Westside coverage area, so
events go to the "beyond" region.

Quirks of this install:
  * The venue record is only a name (no address or coordinates), so every event
    uses the fixed venue constants.
  * Titles carry HTML entities and sometimes the date ("Public Star Party
    &#8211; December 19, 2026"); the base class unescapes them.
  * Events filed under the "Griffith Observatory Foundation" category are donor
    functions (the Infinity Society luncheon), not public programs, and are
    dropped.
  * ``cost`` is empty everywhere, so no price is shown.
"""
from typing import Any, Dict, Optional

from .tribe_events import TribeEventsScraper


class GriffithObservatoryScraper(TribeEventsScraper):
    """Scraper for Griffith Observatory events (Tribe Events REST API)."""

    REGION = 'beyond'

    SOURCE_NAME = 'Griffith Observatory'
    BASE_URL = 'https://griffithobservatory.lacity.gov'
    EVENTS_URL = f'{BASE_URL}/events/'

    VENUE_NAME = 'Griffith Observatory'
    VENUE_ADDRESS = '2800 E Observatory Rd, Los Angeles, CA 90027'
    VENUE_LAT = 34.1182187
    VENUE_LNG = -118.3002933

    # Star parties, solstice walks and talks: the shared classifier files these
    # under Sports, Music and Community, so the observatory's programs are
    # Education across the board.
    DEFAULT_CATEGORY = 'Education'
    CATEGORY_USES_TITLE = False

    def _skip_reason(self, raw: Dict[str, Any], title: str,
                     venue_name: str) -> Optional[str]:
        if 'foundation' in self._category_names(raw):
            return 'donor function, not a public program'
        return None
