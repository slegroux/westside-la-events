"""
Scraper for the Museum of Tolerance (West LA, Pico Blvd).
Source: https://museumoftolerance.com/events

The page is HubSpot server HTML: one ``.filter-card`` per event with a type
tag, a title link and a ``<time>`` whose text reads "Sunday, December 6, 2026
• 2:00 PM". The ``datetime`` attribute is unreliable (it holds the page's
publish stamp, e.g. 2025-09-10, on most cards) so the visible text is the
date. Each event has a detail page (``/event/<slug>``) with a location, a price
line ("Included with Admission", "Free") and the full description; those are
fetched once each, capped.

Year typos: a card can print the wrong year. The listing is an "upcoming"
list, so a past year is only trusted when its weekday agrees with it. When it
does not ("Sunday, December 20, 2025" is a Saturday) the printed month/day is
re-read in the following year, and used only if the weekday then fits and the
date is still ahead. Nothing else is guessed: a past date whose weekday fits
its own year is simply dropped.
"""
import re
from datetime import date, datetime
from typing import List, Optional
from urllib.parse import urlsplit, urlunsplit

from bs4 import Tag

from .base import BaseScraper
from .yearless import la_now
from src.data.models import Event

_DATE_RE = re.compile(
    r'(?P<weekday>[A-Za-z]+),\s+(?P<month>[A-Za-z]+)\s+(?P<day>\d{1,2}),\s+(?P<year>\d{4})'
    r'(?:\s*[•·|-]\s*(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<meridiem>[AaPp])\.?[Mm]\.?)?'
)
_MONTHS = {
    m: i for i, m in enumerate(
        ['january', 'february', 'march', 'april', 'may', 'june', 'july',
         'august', 'september', 'october', 'november', 'december'], start=1)
}
_WEEKDAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
_SKIP_RE = re.compile(r'\bclosed\b|\bclosure\b|members[- ]only|\bsold[- ]out\b', re.I)
_ONLINE_RE = re.compile(r'\bonline\b|\bvirtual\b|\bzoom\b|\bwebinar\b', re.I)
_PRICE_RE = re.compile(r'\$\s*(\d+(?:\.\d{1,2})?)')
# The card's own type tag, where it names a clear kind; anything else is classified.
_TYPE_CATEGORIES = {'screening': 'Film', 'speaker series': 'Education'}


class MuseumOfToleranceScraper(BaseScraper):
    """Scraper for Museum of Tolerance events."""

    BASE_URL = 'https://museumoftolerance.com'
    EVENTS_URL = 'https://museumoftolerance.com/events'
    VENUE_NAME = 'Museum of Tolerance'
    VENUE_ADDRESS = '9786 W Pico Blvd, Los Angeles, CA 90035'
    VENUE_LAT = 34.0539973
    VENUE_LNG = -118.4018041

    # A season is a handful of events; the cap bounds the detail fetches.
    MAX_EVENTS = 20

    def __init__(self):
        super().__init__('Museum of Tolerance')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape...")
        html = self.fetch_page(self.EVENTS_URL)
        if not html:
            self.log("Failed to fetch the events page")
            return []

        cards = []
        for card in self.parse_html(html).select('.filter-card')[:self.MAX_EVENTS]:
            parsed = self._parse_card(card)
            if parsed:
                cards.append(parsed)
        if not cards:
            self.log("No event cards found")
            return []

        self.prefetch_pages([c['url'] for c in cards])
        events: List[Event] = []
        for card in cards:
            event = self._make_event(card, self.fetch_page(card['url']))
            if event:
                events.append(event)
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    # -- listing ------------------------------------------------------------

    def _parse_card(self, card: Tag) -> Optional[dict]:
        link = card.select_one('h4 a[href]')
        time_el = card.select_one('time')
        if not link or not time_el:
            return None
        title = self.clean_text(link.get_text(' '))
        event_date = self._parse_date(self.clean_text(time_el.get_text(' ')), title)
        if not title or not event_date:
            return None
        if _SKIP_RE.search(title):
            self.log(f"  - skipping (closure/members-only/sold out): {title}")
            return None

        tag = card.select_one('.event-card-type')
        summary = card.select_one('.event-summary')
        image = card.select_one('a.event-card-image')
        image_match = re.search(r"url\('([^']+)'\)", (image.get('style') or '') if image else '')
        return {
            'title': title,
            'url': self._clean_url(link['href']),
            'date': event_date,
            'type': self.clean_text(tag.get_text(' ')) if tag else '',
            'summary': self.clean_text(summary.get_text(' ')) if summary else '',
            'image': image_match.group(1) if image_match else '',
        }

    def _clean_url(self, href: str) -> str:
        """Absolute URL without the ``?hsLang=en`` language parameter."""
        parts = urlsplit(self.normalize_url(href, self.BASE_URL))
        return urlunsplit((parts.scheme, parts.netloc, parts.path, '', ''))

    def _parse_date(self, text: str, title: str) -> Optional[datetime]:
        """The card's printed date and time, with the year-typo rule above."""
        m = _DATE_RE.search(text)
        month = _MONTHS.get(m.group('month').lower()) if m else None
        weekday = m.group('weekday').lower() if m else ''
        if not m or not month or weekday not in _WEEKDAYS:
            self.log(f"  - no usable date ({text!r}), skipping: {title}")
            return None

        today = la_now().date()
        day = int(m.group('day'))
        printed = self._safe_date(int(m.group('year')), month, day)
        weekday_index = _WEEKDAYS.index(weekday)
        if printed and printed.weekday() == weekday_index:
            if printed < today:
                return None  # genuinely past
            chosen = printed
        else:
            # The printed weekday disagrees with the printed year, so the year
            # is the typo: take the adjacent year whose weekday fits and that
            # is still ahead (the site has printed 2025 for 2026 and vice versa).
            fits = [d for d in (self._safe_date(int(m.group('year')) + k, month, day) for k in (-1, 1))
                    if d and d >= today and d.weekday() == weekday_index]
            if not fits:
                self.log(f"  - past or inconsistent date ({text!r}), skipping: {title}")
                return None
            chosen = fits[0]
            self.log(f"  ~ year typo in {text!r}; weekday fits {chosen}: {title}")

        hour = minute = 0
        if m.group('hour'):
            hour = int(m.group('hour')) % 12 + (12 if m.group('meridiem').lower() == 'p' else 0)
            minute = int(m.group('minute') or 0)
        return datetime(chosen.year, chosen.month, chosen.day, hour, minute)

    @staticmethod
    def _safe_date(year: int, month: int, day: int) -> Optional[date]:
        try:
            return date(year, month, day)
        except ValueError:
            return None

    # -- detail page and event ----------------------------------------------

    def _make_event(self, card: dict, detail_html: Optional[str]) -> Optional[Event]:
        description = card['summary']
        venue_name, address = self.VENUE_NAME, self.VENUE_ADDRESS
        lat, lng = self.VENUE_LAT, self.VENUE_LNG
        price, is_free, price_note = None, False, ''

        if detail_html:
            soup = self.parse_html(detail_html)
            about = soup.select_one('.event-about')
            if about:
                description = self.clean_text(about.get_text(' '))[:800] or description

            location = soup.select_one('.event-location div')
            location_text = self.clean_text(location.get_text(' ')) if location else ''
            online = _ONLINE_RE.search(location_text) or _ONLINE_RE.search(card['type'])
            # Hybrid ("Museum of Tolerance & Online", or a street address) is in person too.
            in_person = ('museum of tolerance' in location_text.lower()
                         or re.search(r'\b\d{2,6}\s+\w', location_text))
            if online and not in_person:
                self.log(f"  - skipping (online-only): {card['title']}")
                return None
            if location_text and 'museum of tolerance' not in location_text.lower():
                # Held elsewhere: let create_event geocode and filter it.
                venue_name, address, lat, lng = location_text, location_text, None, None

            price_el = soup.select_one('.event-links span')
            price, is_free, price_note = self._parse_price(
                self.clean_text(price_el.get_text(' ')) if price_el else '')

        return self.create_event(
            title=card['title'],
            description=description,
            venue_name=venue_name,
            address=address,
            event_date=card['date'],
            category=_TYPE_CATEGORIES.get(card['type'].lower(), ''),
            url=card['url'],
            image_url=card['image'],
            price=price,
            is_free=is_free,
            price_note=price_note,
            latitude=lat,
            longitude=lng,
        )

    @staticmethod
    def _parse_price(text: str):
        """(price, is_free, price_note) from the detail page's price line."""
        lowered = text.lower()
        if not text:
            return None, False, ''
        if lowered in ('free', 'free admission'):
            return None, True, 'Free'
        if 'included with admission' in lowered:
            return None, False, 'Included with admission'
        amounts = _PRICE_RE.findall(text)
        if amounts:
            return float(amounts[0]), False, text
        return None, False, ''
