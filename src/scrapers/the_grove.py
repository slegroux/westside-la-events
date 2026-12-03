"""
Scraper for The Grove (Caruso open-air shopping centre, Fairfax).
Source: https://thegrovela.com/events/

The events page is server-rendered WordPress. One list holds what is on now
and a second what is coming; both are in the page (the "Load More" buttons only
reveal items that are already there). Each card prints a title, a date line and
sometimes a clock line:

    November 13-December 26, 2026        December 5, 2026 / At 10am
    November 17-December 31 at 6PM & 8PM   December 8, 2026 / From 2pm-6pm
    August 24, 2026 - June 16, 2027

A run is stored date-only (see family_common). A run printed without a year
takes it from its end date, the next one on or after yesterday.

Dropped, and logged: retail housekeeping (holiday hours, sales), the
"Caruso Signature" members' loyalty offers, and runs longer than four months.
Real events such as the tree lighting, Santa brunch and kids' activities stay.
"""
import re
from datetime import date
from typing import Optional, Tuple

from .family_common import PROMO_RE, is_over, span, too_long
from .museum_common import MuseumScraper, _MONTH_NUM, next_occurrence, parse_times

_DATE_LINE_RE = re.compile(
    r'([A-Z][a-z]+)\s+(\d{1,2})(?:,?\s*(\d{4}))?'
    r'(?:\s*[–—-]\s*(?:([A-Z][a-z]+)\s+)?(\d{1,2})(?:,?\s*(\d{4}))?)?'
)


# A store's own marketing session: "Kids Club in Collaboration with Apple TV",
# "Sneaky Sasquatch at Apple". Not an event the Grove itself hosts.
STORE_HOST_RE = re.compile(
    r'\bin\s+collaboration\s+with\b|'
    r'\b(?:at|@)\s+(?:the\s+)?(?:Apple|Nike|Lululemon|Sephora|Samsung|Microsoft)\b', re.I)


def parse_date_line(text: str, today: Optional[date] = None) -> Optional[Tuple[date, Optional[date]]]:
    """(start, end) of a card's date line; end is None for a single day."""
    m = _DATE_LINE_RE.search(text or '')
    if not m:
        return None
    mon1, day1, year1, mon2, day2, year2 = m.groups()
    month1 = _MONTH_NUM.get(mon1[:3].lower())
    month2 = _MONTH_NUM.get((mon2 or mon1)[:3].lower())
    if not month1 or not month2:
        return None
    try:
        if day2 is None:
            if year1:
                return date(int(year1), month1, int(day1)), None
            day = next_occurrence(month1, int(day1), today)
            return (day, None) if day else None
        year_end = int(year2 or year1) if (year2 or year1) else None
        if year_end is None:
            end = next_occurrence(month2, int(day2), today)
            if end is None:
                return None
        else:
            end = date(year_end, month2, int(day2))
        start = date(int(year1) if year1 else end.year, month1, int(day1))
        if start > end:
            start = start.replace(year=start.year - 1)
        return start, end
    except ValueError:
        return None


class TheGroveScraper(MuseumScraper):
    """Scraper for The Grove events."""

    SOURCE_NAME = 'The Grove'
    EVENTS_URL = 'https://thegrovela.com/events/'

    VENUE_NAME = 'The Grove'
    VENUE_ADDRESS = '189 The Grove Dr, Los Angeles, CA 90036'
    VENUE_LAT = 34.0731
    VENUE_LNG = -118.3584

    def __init__(self):
        super().__init__(self.SOURCE_NAME)
        self.base_url = self.EVENTS_URL

    def scrape(self):
        self.log("Starting scrape of The Grove...")
        html = self.fetch_page(self.EVENTS_URL)
        if not html:
            self.log("Failed to fetch the events page")
            return []
        cards = self.parse_html(html).select('.card-row__content')
        if not cards:
            self.log("No event cards on the page (layout changed?); returning no events")
            return []
        events, seen = [], set()
        dropped = {'promo': 0, 'store': 0, 'members': 0, 'too long': 0, 'undated': 0, 'past': 0}
        for card in cards:
            event = self._parse_card(card, dropped)
            if event and event.url not in seen:
                seen.add(event.url)
                events.append(event)
        self.log(f"Scraped {len(events)} event(s) from {len(cards)} card(s); dropped {dropped}")
        return events

    def _parse_card(self, card, dropped):
        link = card.select_one('a.card-row__link')
        title = self.clean_text(link.get_text(' ', strip=True)) if link else ''
        if not title:
            return None
        tags = [self.clean_text(t.get_text(' ', strip=True)) for t in card.select('.card-row__category')]
        if PROMO_RE.search(title):
            self.log(f"  - dropping '{title}': retail housekeeping")
            dropped['promo'] += 1
            return None
        if STORE_HOST_RE.search(title):
            self.log(f"  - dropping '{title}': a store's own session")
            dropped['store'] += 1
            return None
        if tags and set(tags) <= {'Caruso Signature'}:
            self.log(f"  - dropping '{title}': members' loyalty offer")
            dropped['members'] += 1
            return None
        date_el, time_el = card.select_one('.date'), card.select_one('.time')
        date_text = self.clean_text(date_el.get_text(' ', strip=True)) if date_el else ''
        days = parse_date_line(date_text)
        if not days:
            self.log(f"  - skipping '{title}': no readable date ({date_text!r})")
            dropped['undated'] += 1
            return None
        start_day, end_day = days
        if too_long(start_day, end_day):
            self.log(f"  - dropping '{title}': a {(end_day - start_day).days}-day run")
            dropped['too long'] += 1
            return None
        time_text = self.clean_text(time_el.get_text(' ', strip=True)) if time_el else ''
        start_clock, end_clock = parse_times(time_text or date_text)
        start, end = span(start_day, end_day, start_clock, end_clock)
        if is_over(start, end, has_time=start_clock is not None):
            dropped['past'] += 1
            return None
        excerpt = card.select_one('.card-row__excerpt p')
        image = card.select_one('figure.card-row__image')
        image_match = re.search(r"url\('([^']+)'\)", (image or {}).get('style', '') if image else '')
        return self.make_event(
            title, start, self.normalize_url(link.get('href', ''), self.EVENTS_URL),
            end=end,
            description=self.clean_text(excerpt.get_text(' ', strip=True)).rstrip('…') if excerpt else '',
            image_url=image_match.group(1) if image_match else '',
            category='Family' if 'Family' in tags else '',
        )
