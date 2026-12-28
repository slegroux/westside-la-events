"""
Scraper for Craft Contemporary (Miracle Mile).
Source: https://www.craftcontemporary.org/programs/

Programs are a WordPress custom post type; the archive page is server HTML, one
``div.program`` per dated occurrence:

    <p class="date">Thursday, December 3, 2026</p>
    <p class="category"><a>Makers Night</a></p>
    <h3><a href=".../programs/<slug>/">Title</a></h3>
    <p class="time-price"><span>6:00pm - 8:00pm</span><span>$12 public / members free</span></p>

(The REST ``program`` route is no use: its date is the post's publish date.)
The archive paginates; page 1 and at most two more are read, following the
``rel="next"`` link. Recurring drop-ins (Maker-in-Residence) are listed once per
dated day, which is what is kept; nothing is generated. Member events are dropped.

A program that recurs shares one permalink, so its URL gets a ``#YYYY-MM-DD``
fragment whenever the same URL appears on more than one date.
"""
import re
from collections import Counter
from datetime import datetime
from typing import List, Optional, Tuple

from bs4 import Tag
from dateutil import parser as date_parser

from .base import BaseScraper
from .yearless import la_now, parse_time_range
from .museum_exhibitions import Exhibitions, with_exhibitions
from src.data.models import Event

_DATE_RE = re.compile(r'[A-Za-z]+,\s+([A-Za-z]+\s+\d{1,2},\s+\d{4})')
_AMOUNT_RE = re.compile(r'\$\s*(\d+(?:\.\d{1,2})?)')


@with_exhibitions(Exhibitions(
    urls=('https://www.craftcontemporary.org/exhibitions/',),
    card='section.exhibitions article', title='h4', date='.date',
    venue=('Craft Contemporary', '5814 Wilshire Blvd, Los Angeles, CA 90036', 34.0622644, -118.355555),
))
class CraftContemporaryScraper(BaseScraper):
    """Scraper for Craft Contemporary programs."""

    BASE_URL = 'https://www.craftcontemporary.org'
    PROGRAMS_URL = 'https://www.craftcontemporary.org/programs/'
    VENUE_NAME = 'Craft Contemporary'
    VENUE_ADDRESS = '5814 Wilshire Blvd, Los Angeles, CA 90036'
    VENUE_LAT = 34.0622644
    VENUE_LNG = -118.355555

    # Page 1 plus at most two more.
    MAX_PAGES = 3

    def __init__(self):
        super().__init__('Craft Contemporary')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape...")
        programs: List[Tag] = []
        page_url: Optional[str] = self.PROGRAMS_URL
        for _ in range(self.MAX_PAGES):
            html = self.fetch_page(page_url)
            if not html:
                self.log(f"Failed to fetch {page_url}")
                break
            soup = self.parse_html(html)
            programs.extend(soup.select('.programs-list .program'))
            nxt = soup.select_one('link[rel="next"]')
            page_url = nxt.get('href') if nxt else None
            if not page_url:
                break

        parsed = [p for p in (self._parse_program(el) for el in programs) if p]
        repeats = Counter(p['url'] for p in parsed)
        events: List[Event] = []
        for p in parsed:
            if repeats[p['url']] > 1:
                p['url'] = f"{p['url']}#{p['date']:%Y-%m-%d}"
            event = self._make_event(p)
            if event:
                events.append(event)

        self.log(f"Scraped {len(events)} upcoming event(s) from {len(programs)} program row(s)")
        return events

    def _parse_program(self, el: Tag) -> Optional[dict]:
        link = el.select_one('h3 a[href]')
        date_el = el.select_one('p.date')
        if not link or not date_el:
            return None
        title = self.clean_text(link.get_text(' '))

        category_el = el.select_one('p.category')
        category = self.clean_text(category_el.get_text(' ')) if category_el else ''
        if 'member' in category.lower():
            self.log(f"  - skipping (members-only): {title}")
            return None

        m = _DATE_RE.search(self.clean_text(date_el.get_text(' ')))
        if not m:
            self.log(f"  - no usable date, skipping: {title}")
            return None
        try:
            day = date_parser.parse(m.group(1))
        except (ValueError, OverflowError) as e:  # "Decmber 3", "February 30"
            self.log(f"  - unreadable date {m.group(1)!r}, skipping: {title} ({e})")
            return None
        if day.date() < la_now().date():
            return None

        spans = [self.clean_text(s.get_text(' ')) for s in el.select('p.time-price span')]
        times = parse_time_range(spans[0], default_pm=False) if spans else None
        start, end = (times if times else (None, None))
        event_date = datetime.combine(day.date(), start) if start else day
        end_date = datetime.combine(day.date(), end) if end else None

        excerpt = el.select_one('.excerpt')
        img = el.select_one('img')
        return {
            'title': title,
            'url': self.normalize_url(link['href'], self.BASE_URL),
            'date': event_date,
            'end': end_date,
            'cost': spans[1] if len(spans) > 1 else '',
            'description': self.clean_text(excerpt.get_text(' ')) if excerpt else '',
            'image': self.normalize_url(img.get('src', ''), self.BASE_URL) if img else '',
        }

    def _make_event(self, p: dict) -> Optional[Event]:
        price, is_free, price_note = self._parse_cost(p['cost'])
        return self.create_event(
            title=p['title'],
            description=p['description'],
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=p['date'],
            end_date=p['end'],
            url=p['url'],
            image_url=p['image'],
            price=price,
            is_free=is_free,
            price_note=price_note,
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    @staticmethod
    def _parse_cost(text: str) -> Tuple[Optional[float], bool, str]:
        """(price, is_free, price_note) from "$12 public / members free" and the like."""
        text = re.sub(r'\s*\bRSVP\b\s*$', '', text or '').strip()
        if not text:
            return None, False, ''
        if text.lower() in ('free', 'free admission'):
            return None, True, 'Free'
        amounts = _AMOUNT_RE.findall(text)
        price = float(amounts[0]) if amounts else None  # the public price comes first
        return price, False, text[0].upper() + text[1:]
