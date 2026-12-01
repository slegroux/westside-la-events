"""
Scraper for Catalina Jazz Club (6725 W Sunset Blvd, Hollywood).
Source: https://catalinajazzclub.com/  (home page ONLY)

The club's WordPress home page embeds a TicketWeb event list (about four weeks
of shows). Every other path on the site (``/events/``, ``/wp-json/``, the
``/tm-event/`` pages) answers 403 to plain requests, so this scraper reads the
home page and nothing else. Each ``div.tw-section`` holds one show:

    Dec / 2                                   # month abbreviation / day
    <div class="tw-name"><a href=".../tm-event/<slug>/">Title</a></div>
    Wednesday  Doors: 7:00 pm / Show: 8:30 pm
    $35.90 - $46.70                           # price range

The year is not shown. It is resolved from the named weekday (see
``src.utils.dates.resolve_year``); a date whose weekday matches no near year is
skipped. The event starts at the show time (doors time is kept in the
description). A price range is stored as its low end with the range in
``price_note``. If the home page ever returns 403 the scraper logs it and
returns nothing (it never tries other paths or works around the block).
"""
import re
from datetime import datetime
from typing import List, Optional

from .base import BaseScraper
from .weekly import la_now
from src.data.models import Event
from src.utils.dates import named_weekday, resolve_year

_MONTHS = {m: i for i, m in enumerate(
    ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}


class CatalinaJazzClubScraper(BaseScraper):
    """Scraper for Catalina Jazz Club's home-page show list."""

    REGION = 'beyond'

    BASE_URL = 'https://catalinajazzclub.com'
    HOME_URL = 'https://catalinajazzclub.com/'

    VENUE_NAME = 'Catalina Jazz Club'
    VENUE_ADDRESS = '6725 W Sunset Blvd, Los Angeles, CA 90028'
    VENUE_LAT = 34.0982237
    VENUE_LNG = -118.3373914

    _TIME_RE = re.compile(r'(\d{1,2})(?::(\d{2}))?\s*([ap]m)', re.I)
    _PRICE_RE = re.compile(r'\$\s*(\d+(?:\.\d+)?)')

    def __init__(self):
        super().__init__(self.VENUE_NAME)
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Catalina Jazz Club (home page only)...")
        events: List[Event] = []

        html = self.fetch_page(self.HOME_URL, retry=1)
        if not html:
            self.log("Failed to fetch the home page (blocked or down); not trying other paths")
            return events

        sections = self.parse_html(html).select('.tw-section')
        self.log(f"Found {len(sections)} listed show(s)")

        now = la_now()
        seen = set()
        for section in sections:
            try:
                event = self._parse_section(section, now)
            except Exception as e:
                self.log(f"  ✗ error parsing show: {e}")
                continue
            if not event or event.url in seen:
                continue
            seen.add(event.url)
            events.append(event)

        if not events:
            self.log("No upcoming shows found")
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _parse_section(self, section, now: datetime) -> Optional[Event]:
        name_el = section.select_one('.tw-name')
        title = self.clean_text(name_el.get_text(' ', strip=True)) if name_el else ''

        month_el = section.select_one('.name-of-month')
        day_el = section.select_one('.date-of-month')
        month = _MONTHS.get((month_el.get_text(strip=True) if month_el else '')[:3].lower())
        day_text = day_el.get_text(strip=True) if day_el else ''
        if not title or not month or not day_text.isdigit():
            self.log("  - skipping show without title/date")
            return None

        weekday_el = section.select_one('.tw-day-of-week')
        weekday = named_weekday(weekday_el.get_text() if weekday_el else '')
        show = self._time(section.select_one('.tw-event-time'))
        doors = self._time(section.select_one('.tw-event-door-time'))
        start_time = show or doors
        if not start_time:
            self.log(f"  - skipping '{title}': no show or doors time")
            return None

        start = resolve_year(month, int(day_text), weekday,
                             hour=start_time[0], minute=start_time[1], now=now,
                             years_ahead=1)  # the list spans weeks, never years
        if not start:
            self.log(f"  - skipping '{title}': date {month}/{day_text} doesn't resolve to a year")
            return None
        if start < now:
            return None

        link = (name_el.find('a', href=True) if name_el else None)
        href = link['href'].strip() if link else ''
        url = f"{href or self.HOME_URL}#{start:%Y-%m-%d}"

        parts = []
        if doors and show:
            parts.append(f"Doors {self._fmt(doors)}, show {self._fmt(show)}.")
        age_el = section.select_one('.tw-age-restriction')
        if age_el and age_el.get_text(strip=True):
            parts.append(f"{age_el.get_text(strip=True)}.")

        image = section.select_one('.tw-image img')
        price, price_note = self._price(section.select_one('.tw-price'))

        return self.create_event(
            title=title,
            description=' '.join(parts),
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            url=url,
            image_url=image.get('src', '').strip() if image else '',
            category='Music',
            price=price,
            price_note=price_note,
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    def _time(self, el) -> Optional[tuple]:
        m = self._TIME_RE.search(el.get_text(' ', strip=True)) if el else None
        if not m:
            return None
        hour = int(m.group(1)) % 12 + (12 if m.group(3).lower() == 'pm' else 0)
        return hour, int(m.group(2) or 0)

    @staticmethod
    def _fmt(hm: tuple) -> str:
        return datetime(2000, 1, 1, *hm).strftime('%-I:%M %p').lower()

    def _price(self, el):
        """(low price, note): a range keeps its text as the note."""
        text = el.get_text(' ', strip=True) if el else ''
        amounts = self._PRICE_RE.findall(text)
        if not amounts:
            return None, ''
        low = min(float(a) for a in amounts)
        return low, (text if len(set(amounts)) > 1 else '')
