"""
Scraper for Alva's Showroom (San Pedro).
Source: https://alvasshowroom.com/

A 400-seat listening room at 1417 W 8th St whose calendar runs on WordPress +
The Events Calendar ("Tribe"), so the shared TribeEventsScraper reads its REST
API. Two things are specific to this install:

  * The programme is mixed (tribute bands, Celtic and Hawaiian nights, rock),
    and the venue sets no Tribe categories, so only jazz is kept: an event stays
    when its title or description matches a jazz keyword (``JAZZ_RE``). The
    kept/dropped counts are logged on every run.
  * Costs arrive HTML-escaped (``&#036;30.00``); the base class unescapes them.

San Pedro is outside the Westside box, so REGION = 'beyond'.

NOT REGISTERED: the host closes connections from the project's configured
``...Bot/1.0`` user agent (HTTP clients with other user agents are served), so
a live run returns nothing. The parser is complete and tested offline; it needs
a decision on the user agent before it goes into SCRAPER_MAP and config.
"""
import re
from typing import Any, Dict, List, Optional

from .tribe_events import TribeEventsScraper
from src.data.models import Event


class AlvasShowroomScraper(TribeEventsScraper):
    """Jazz events at Alva's Showroom (Tribe Events REST API, jazz-keyword filter)."""

    REGION = 'beyond'

    SOURCE_NAME = "Alva's Showroom"
    BASE_URL = 'https://alvasshowroom.com'
    EVENTS_URL = f'{BASE_URL}/'

    VENUE_NAME = "Alva's Showroom"
    VENUE_ADDRESS = '1417 W 8th St, San Pedro, CA 90732'
    VENUE_LAT = 33.7369298
    VENUE_LNG = -118.3081621

    DEFAULT_CATEGORY = 'Music'

    JAZZ_RE = re.compile(
        r'\b(jazz|jazzy|swing|big band|bebop|bossa|jam session|trio|quartet|quintet|'
        r'sextet|octet|standards|crooner)\b',
        re.IGNORECASE,
    )

    def scrape(self) -> List[Event]:
        self._kept = self._dropped = 0
        events = super().scrape()
        self.log(f"Jazz filter: kept {self._kept}, dropped {self._dropped} non-jazz event(s)")
        return events

    def _venue(self, raw: Dict[str, Any]):
        # One fixed room; the API's venue record has no coordinates.
        return self.VENUE_NAME, self.VENUE_ADDRESS, self.VENUE_LAT, self.VENUE_LNG

    def _skip_reason(self, raw: Dict[str, Any], title: str,
                     venue_name: str) -> Optional[str]:
        if 'cancelled' in title.lower() or 'canceled' in title.lower():
            return 'cancelled'
        text = f"{title} {self._strip_html(raw.get('description') or '')}"
        if not self.JAZZ_RE.search(text):
            self._dropped += 1
            return 'not jazz'
        self._kept += 1
        return None
