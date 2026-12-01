"""
Scraper for The Session Room (Gardena jazz supper club).
Source: https://sessionroom.co/

The home page is static HTML with two views of the same schedule:

1. ``<script id="srEvents" type="application/json">`` -- a list of
   ``{"date": "2026-12-05", "title", "time": "6:45pm-11pm", "desc", "href"}``
   with full ISO dates. Preferred whenever it is present.
2. ``<ul class="jazz-dates">`` -- ``<li><strong>Dec 5</strong> ... Dave Tull Duo
   ... $75</li>``. The year is not shown, so when the JSON is missing we infer it
   as the next occurrence of that month/day on or after (today - 1 day).

The list also carries the ticket price, which is matched to the JSON events by
month/day. The ``<p class="jazz-fine">`` line ("Doors 6:45 - Dinner 7:00 - Sets
7:30 & 9:00") goes into the description, and supplies the start time (doors) in
the list-only fallback.

The venue publishes no street address (it is sent with the ticket), so events
are placed at Gardena's city centre; they are inside LA County and in the
"beyond" tab.
"""
import json
import re
from datetime import datetime, timedelta
from typing import List, Optional

from .base import BaseScraper
from .weekly import WEEKDAYS, la_now
from src.data.models import Event

_MONTHS = {m: i for i, m in enumerate(
    ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}


_WEEKDAY_ABBR = {name[:3]: i for name, i in WEEKDAYS.items()}


class SessionRoomScraper(BaseScraper):
    """Scraper for The Session Room's supper-club dates."""

    REGION = 'beyond'

    BASE_URL = 'https://sessionroom.co'
    HOME_URL = 'https://sessionroom.co/'
    JAZZ_URL = 'https://sessionroom.co/jazz/'

    VENUE_NAME = 'The Session Room'
    VENUE_ADDRESS = 'Gardena, CA'
    VENUE_LAT = 33.8815601   # Gardena city centre: no street address is published
    VENUE_LNG = -118.2935879

    _TIME_RE = re.compile(r'(\d{1,2})(?::(\d{2}))?\s*([ap]m)', re.I)
    _DOORS_RE = re.compile(r'Doors\s+(\d{1,2})(?::(\d{2}))?', re.I)
    _WEEKDAY_RE = re.compile(r'\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*\b', re.I)
    _MD_RE = re.compile(r'([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})')
    _PRICE_RE = re.compile(r'\$\s*(\d+(?:\.\d+)?)')

    def __init__(self):
        super().__init__(self.VENUE_NAME)
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of The Session Room...")
        events: List[Event] = []

        html = self.fetch_page(self.HOME_URL)
        if not html:
            self.log("Failed to fetch The Session Room home page")
            return events

        soup = self.parse_html(html)
        schedule = self._schedule_line(soup)
        listed = self._listed_dates(soup)
        items = self._json_items(soup)
        if not items:
            self.log("No srEvents JSON; falling back to the dates list (year inferred)")
            items = self._items_from_list(listed, schedule)

        now = la_now()
        seen = set()
        for item in items:
            try:
                event = self._build_event(item, listed, schedule)
            except Exception as e:
                self.log(f"  ✗ error parsing '{item.get('title', '')}': {e}")
                continue
            if not event or event.event_date < now or event.url in seen:
                continue
            seen.add(event.url)
            events.append(event)

        if not events:
            self.log("No upcoming events found")
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    # -- extraction -----------------------------------------------------

    @staticmethod
    def _schedule_line(soup) -> str:
        el = soup.select_one('.jazz-fine')
        return el.get_text(' ', strip=True).replace('·', '-') if el else ''

    def _listed_dates(self, soup) -> dict:
        """{(month, day): {'who', 'note', 'price'}} from the jazz-dates list."""
        listed = {}
        for li in soup.select('ul.jazz-dates li'):
            strong = li.find('strong')
            m = self._MD_RE.search(strong.get_text(' ', strip=True)) if strong else None
            month = _MONTHS.get(m.group(1).lower()) if m else None
            if not month:
                continue
            who = li.select_one('.who')
            note = li.select_one('.muted')
            price = self._PRICE_RE.search(li.select_one('.seat').get_text()) if li.select_one('.seat') else None
            wd = self._WEEKDAY_RE.search(strong.get_text(' ', strip=True))
            listed[(month, int(m.group(2)))] = {
                'weekday': _WEEKDAY_ABBR[wd.group(1).lower()] if wd else None,
                'who': self.clean_text(who.get_text(' ', strip=True)) if who else '',
                'note': self.clean_text(note.get_text(' ', strip=True)) if note else '',
                'price': float(price.group(1)) if price else None,
            }
        return listed

    def _json_items(self, soup) -> List[dict]:
        script = soup.find('script', id='srEvents')
        if not script:
            return []
        try:
            data = json.loads(script.string or script.get_text() or '[]')
        except ValueError:
            self.log("srEvents JSON is malformed")
            return []
        return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []

    # A year-less date is read as an upcoming one only within this many days
    # ahead (about two months, which covers a Nov/Dec page listing Jan/Feb). A
    # date further out is a stale entry, not a show to move forward a year.
    _LIST_HORIZON_DAYS = 92

    def _items_from_list(self, listed: dict, schedule: str) -> List[dict]:
        """Build items from the year-less list; stale dates are dropped."""
        floor = (la_now() - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        horizon = floor + timedelta(days=self._LIST_HORIZON_DAYS)
        items = []
        for (month, day), info in listed.items():
            if not info['who']:
                continue
            date = None
            for year in (floor.year, floor.year + 1):
                try:
                    candidate = datetime(year, month, day)
                except ValueError:
                    continue
                if not floor <= candidate <= horizon:
                    continue
                if info.get('weekday') is not None and candidate.weekday() != info['weekday']:
                    continue
                date = candidate
                break
            if not date:
                self.log(f"  - dropping year-less date {month}/{day} (stale or weekday mismatch): {info['who']}")
                continue
            items.append({
                'date': date.strftime('%Y-%m-%d'),
                'title': f"Jazz Supper Club — {info['who']}",
                'time': '',
                'desc': info['note'],
                'href': self.JAZZ_URL,
            })
        return items

    # -- event building -------------------------------------------------

    def _build_event(self, item: dict, listed: dict, schedule: str) -> Optional[Event]:
        title = self.clean_text(str(item.get('title', '')))
        try:
            day = datetime.strptime(str(item.get('date', '')), '%Y-%m-%d')
        except ValueError:
            self.log(f"  - skipping '{title}': no valid date")
            return None
        hm = self._start_time(item.get('time', ''), schedule)
        if not title or not hm:
            self.log(f"  - skipping '{title}' on {day:%Y-%m-%d}: no title or start time")
            return None
        start = day.replace(hour=hm[0], minute=hm[1])

        info = listed.get((day.month, day.day), {})
        price = info.get('price')
        description = self.clean_text(' '.join(
            p for p in (item.get('desc', ''), schedule) if p))

        # One URL per night: keep the page's own anchor for deep-linking but
        # always add the date, so a shared anchor cannot merge several nights.
        base, _, anchor = self.normalize_url(
            str(item.get('href') or self.JAZZ_URL), self.HOME_URL).partition('#')
        url = f"{base}#{anchor + '-' if anchor else ''}{day:%Y-%m-%d}"

        return self.create_event(
            title=title,
            description=description,
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            url=url,
            category='Music',
            price=price,
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    def _start_time(self, time_text: str, schedule: str) -> Optional[tuple]:
        """Start of the stated time range, else the doors time (evening)."""
        m = self._TIME_RE.search(time_text or '')
        if m:
            return int(m.group(1)) % 12 + (12 if m.group(3).lower() == 'pm' else 0), int(m.group(2) or 0)
        m = self._DOORS_RE.search(schedule or '')
        if m:  # supper club doors are in the evening
            return int(m.group(1)) % 12 + 12, int(m.group(2) or 0)
        return None
