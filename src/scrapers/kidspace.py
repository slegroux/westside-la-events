"""
Scraper for Kidspace Children's Museum (Pasadena).
Source: https://kidspacemuseum.org/calendar/

Events come from The Events Calendar REST API through the shared
TribeEventsScraper. Pasadena is outside the Westside, so events go to the
"beyond" region.

Quirks of this install:
  * The calendar mixes real programs with housekeeping: "Museum Closed" days
    (category "Museum Closed", all-day) and other all-day notices. Both are
    dropped.
  * ``cost`` is "Free" on the free days, "Included with Admission" on regular
    programs and empty otherwise; the base parser maps these.
  * The category is left to the shared classifier (DEFAULT_CATEGORY is empty).
"""
import re
from typing import Any, Dict, Optional

from .tribe_events import TribeEventsScraper


class KidspaceScraper(TribeEventsScraper):
    """Scraper for Kidspace Children's Museum (Tribe Events REST API)."""

    REGION = 'beyond'

    SOURCE_NAME = 'Kidspace Museum'
    BASE_URL = 'https://kidspacemuseum.org'
    EVENTS_URL = f'{BASE_URL}/calendar/'

    VENUE_NAME = 'Kidspace Children’s Museum'
    VENUE_ADDRESS = '480 N Arroyo Blvd, Pasadena, CA 91103'
    VENUE_LAT = 34.1550385
    VENUE_LNG = -118.1642131

    DEFAULT_CATEGORY = ''
    CATEGORY_USES_TITLE = False

    _CLOSURE_RE = re.compile(r'\bclos(?:ed|ure)\b', re.I)

    def _skip_reason(self, raw: Dict[str, Any], title: str,
                     venue_name: str) -> Optional[str]:
        if self._CLOSURE_RE.search(f'{title} {self._category_names(raw)}'):
            return 'closure notice'
        if raw.get('all_day'):
            return 'all-day notice'
        return None
