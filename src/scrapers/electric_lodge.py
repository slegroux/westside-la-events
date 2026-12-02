"""
Scraper for Electric Lodge, a performance space in Venice.
Source: https://www.electriclodge.org/events

The site is on Wix, but its events page is not a Wix Events widget (so the
shared wix_events.py adapter finds nothing): it is a hand-built stack of text
blocks, one per show. Each block holds one rich-text element starting with the
date ("Friday, December 4" / "8:00 PM" / "$15 Tickets" / blurb), another with
the title, and a ticket button. Year-less dates are placed in the next 10
months. A weekday that disagrees with its date (the site has typos) is not
guessed at: that block is skipped and logged. A run given as a date range with
only "select dates" for times becomes one event spanning the run.
"""
import re
from datetime import date
from typing import List

from .theater_runs import (
    TheaterScraper, now_la, parse_clock, parse_date_range, resolve_date,
    month_number, _MONTH, _WEEKDAY,
)
from src.data.models import Event

_RTE = {'data-testid': 'richTextElement'}
_SINGLE_RE = re.compile(rf'^(?:({_WEEKDAY}),?\s+)?({_MONTH})\s*(\d{{1,2}})$', re.I)
_PRICE_RE = re.compile(r'\$\s?(\d+(?:\.\d{2})?)(?:\s*[-–]\s*\$\s?(\d+(?:\.\d{2})?))?')
_SKIP_RE = re.compile(r'blood drive', re.I)
_DOW = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']


class ElectricLodgeScraper(TheaterScraper):
    """Shows, variety nights and holiday productions at Electric Lodge."""

    VENUE_NAME = 'Electric Lodge'
    VENUE_ADDRESS = '1416 Electric Ave, Venice, CA 90291'
    VENUE_LAT = 33.9911469
    VENUE_LNG = -118.4654362

    def __init__(self):
        super().__init__('Electric Lodge')
        self.base_url = 'https://www.electriclodge.org'
        self.events_url = f'{self.base_url}/events'

    def scrape(self) -> List[Event]:
        self.log("Starting scrape...")
        html = self.fetch_page(self.events_url)
        if not html:
            self.log("Failed to fetch the events page")
            return []
        events = self.parse_events(html, now_la().date())
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    @staticmethod
    def _strings(el) -> List[str]:
        return [s.replace('​', '').strip() for s in el.stripped_strings
                if s.replace('​', '').strip()]

    def parse_events(self, html: str, today: date) -> List[Event]:
        soup = self.parse_html(html)
        events: List[Event] = []
        seen = set()
        for body in soup.find_all(attrs=_RTE):
            lines = self._strings(body)
            if not lines or not self._is_date_line(lines[0], today):
                continue
            block = body
            while block.parent is not None and len(block.find_all(attrs=_RTE)) < 2:
                block = block.parent
            title_el = next((el for el in block.find_all(attrs=_RTE) if el is not body), None)
            if title_el is None or id(block) in seen:
                continue
            seen.add(id(block))
            title = self.clean_text(' '.join(self._strings(title_el)))
            link = block.find('a', href=re.compile(r'^https?://'))
            events.extend(self.parse_block(
                title, lines, link['href'] if link else self.events_url, today))
        return events

    def _is_date_line(self, line: str, today: date) -> bool:
        return bool(_SINGLE_RE.match(line) or parse_date_range(line, today))

    def parse_block(self, title: str, lines: List[str], url: str, today: date) -> List[Event]:
        if _SKIP_RE.search(title):
            self.log(f"  - not a performance, skipping: {title}")
            return []
        date_line, rest = lines[0], lines[1:]
        text = ' '.join(rest)
        hm = parse_clock(rest[0]) if rest else None
        price, price_note, is_free = None, '', False
        m = _PRICE_RE.search(text)
        if m and m.group(2):
            price_note = f"${m.group(1)}–${m.group(2)}"
        elif m:
            price = float(m.group(1))
        elif re.search(r'\bfree\b', ' '.join(rest[:3]), re.I):
            is_free = True
        description = self.clean_text(' '.join(
            l for l in rest if not _PRICE_RE.search(l) and not parse_clock(l)
            and not l.lower().startswith('free')))

        single = _SINGLE_RE.match(date_line)
        if single:
            weekday, month, day = single.groups()
            d = resolve_date(month_number(month), int(day), None, today)
            if not d:
                self.log(f"  - date not usable ({date_line!r}): {title}")
                return []
            if weekday and d.weekday() != _DOW.index(weekday.lower()[:3]):
                self.log(f"  - weekday and date disagree ({date_line!r}), skipping: {title}")
                return []
            return self.run_events(title, url, d, d, description=description, single_time=hm,
                                   price=price, price_note=price_note, is_free=is_free)

        start, end = parse_date_range(date_line, today)
        # Times for a run read "on Select Weekend Dates": keep them in the text.
        when = rest[0] if rest and parse_clock(rest[0]) else ''
        return self.run_events(title, url, start, end,
                               description=self.clean_text(f"{when}. {description}" if when else description),
                               price=price, price_note=price_note, is_free=is_free)
