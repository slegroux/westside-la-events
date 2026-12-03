"""
Scraper for Westfield Century City (shopping centre, Century City).
Source: https://www.westfield.com/en/united-states/centurycity/events

The page is server-rendered Next.js. Each card carries a store name (or
"Community" or nothing), a title and two ``<time datetime="...">`` instants, UTC
with the real offset, so the LA date and clock come from those and need no year
inference. A run over several days is stored date-only (see family_common); a
single day keeps its clock.

Most of the list is store marketing. Kept: cards with no store name (the
centre's own programme: snow shows, Santa) and store cards whose title names a
real activity (class, workshop, tasting, concert, kids). Dropped, and logged:
store cards without such a word, anything PROMO_RE names (re-openings, shopping
experiences, giveaways), and runs longer than four months.
"""
import re
from typing import Optional

from .family_common import PROMO_RE, is_over, la_naive_from_iso, span, too_long
from .museum_common import MuseumScraper

_ACTIVITY_RE = re.compile(
    r'\b(?:class(?:es)?|workshops?|crafts?|tastings?|concerts?|performances?|'
    r'kids?|storytime|story\s+time|notte|party|santa|snow(?:fall)?|live)\b',
    re.I,
)
# A card label that is a community programme, not a store.
_NOT_A_STORE = {'', 'community', 'centre', 'center'}


class WestfieldCenturyCityScraper(MuseumScraper):
    """Scraper for Westfield Century City events."""

    SOURCE_NAME = 'Westfield Century City'
    SITE = 'https://www.westfield.com'
    EVENTS_URL = 'https://www.westfield.com/en/united-states/centurycity/events'

    VENUE_NAME = 'Westfield Century City'
    VENUE_ADDRESS = '10250 Santa Monica Blvd, Los Angeles, CA 90067'
    VENUE_LAT = 34.0586
    VENUE_LNG = -118.4178

    def __init__(self):
        super().__init__(self.SOURCE_NAME)
        self.base_url = self.EVENTS_URL

    def scrape(self):
        self.log("Starting scrape of Westfield Century City...")
        html = self.fetch_page(self.EVENTS_URL)
        if not html:
            self.log("Failed to fetch the events page")
            return []
        cards = self.parse_html(html).select('li[class*="EventsCampaignsList_card"]')
        if not cards:
            self.log("No event cards on the page (layout changed?); returning no events")
            return []
        events, seen = [], set()
        dropped = {'store marketing': 0, 'too long': 0, 'undated': 0, 'past': 0}
        for card in cards:
            event = self._parse_card(card, dropped)
            if event and event.url not in seen:
                seen.add(event.url)
                events.append(event)
        self.log(f"Scraped {len(events)} event(s) from {len(cards)} card(s); dropped {dropped}")
        return events

    def _text(self, card, fragment: str) -> str:
        el = card.select_one(f'[class*="EventsCampaignsList_{fragment}"]')
        return self.clean_text(el.get_text(' ', strip=True)) if el else ''

    def _parse_card(self, card, dropped) -> Optional[object]:
        title = self._text(card, 'name')
        link = card.select_one('a[href]')
        if not title or not link:
            return None
        store = self._text(card, 'category')
        is_store = store.lower() not in _NOT_A_STORE
        if PROMO_RE.search(title) or (is_store and not _ACTIVITY_RE.search(title)):
            self.log(f"  - dropping '{title}' ({store or 'centre'}): store marketing")
            dropped['store marketing'] += 1
            return None
        times = card.select('time[datetime]')
        start = la_naive_from_iso(times[0]['datetime']) if times else None
        end = la_naive_from_iso(times[-1]['datetime']) if len(times) > 1 else None
        if start is None:
            self.log(f"  - skipping '{title}': no readable date")
            dropped['undated'] += 1
            return None
        end_day = end.date() if end else None
        if too_long(start.date(), end_day):
            self.log(f"  - dropping '{title}': a {(end_day - start.date()).days}-day run")
            dropped['too long'] += 1
            return None
        single_day = end is None or end.date() == start.date()
        start_clock = (start.hour, start.minute) if single_day else None
        end_clock = (end.hour, end.minute) if end and single_day else None
        start, end = span(start.date(), end_day, start_clock, end_clock)
        if is_over(start, end, has_time=start_clock is not None):
            dropped['past'] += 1
            return None
        image = card.select_one('img')
        image_url = (image.get('src') or '').replace('w=3840', 'w=640') if image else ''
        return self.make_event(
            title, start, self.normalize_url(link['href'], self.SITE), end=end,
            description=f"At {store}, {self.VENUE_NAME}." if is_store else '',
            image_url=image_url,
        )
