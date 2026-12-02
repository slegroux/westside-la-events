"""
Scraper for the Troubadour (West Hollywood music club).
Source: https://www.troubadour.com/events

The events page is an AXS "Showtime" site. The first page of the list holds
about a dozen ``div.eventItem`` blocks, each with a year-less date ("Fri. Dec
04"), title, support acts and ticket button. Only that first page is read:
further pages come from an ``events_ajax`` endpoint that answers 403 without a
Referer, and we do not send one to get past that.

The list has no times, so each show's detail page is fetched once for its
"Event Starts" time (capped, and under a time budget). A show whose time cannot
be read is skipped rather than given a made-up one. Year-less dates go through
``yearless.py``.
"""
import re
import time as time_module
from datetime import datetime
from typing import List, Optional

from .base import BaseScraper, DeadlineSession
from .yearless import la_now, parse_time_range, parse_yearless_date
from src.data.models import Event


class TroubadourScraper(BaseScraper):
    """Scraper for the Troubadour's first page of upcoming shows."""

    BASE_URL = 'https://www.troubadour.com'
    LISTING_URL = 'https://www.troubadour.com/events'

    VENUE_NAME = 'Troubadour'
    VENUE_ADDRESS = '9081 Santa Monica Blvd, West Hollywood, CA 90069'
    # OpenStreetMap's position for 9081 Santa Monica Blvd; inside the
    # Westside coverage box, so the default region applies.
    VENUE_LAT = 34.0816145
    VENUE_LNG = -118.3893521

    # One request per show for its start time; the list shows ~12.
    MAX_DETAIL_FETCHES = 14
    # The runner discards everything at 120 s, so stop fetching well before.
    SCRAPE_BUDGET_SECONDS = 80

    def __init__(self):
        super().__init__('Troubadour')
        self.base_url = self.BASE_URL
        self._deadline = float('inf')
        self.session = DeadlineSession(self.session, self)

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of the Troubadour...")
        self._deadline = time_module.monotonic() + self.SCRAPE_BUDGET_SECONDS
        events: List[Event] = []

        html = self.fetch_page(self.LISTING_URL)
        if not html:
            self.log("Failed to fetch the Troubadour events page")
            return events

        items = self.parse_html(html).select('div.eventItem')
        self.log(f"Found {len(items)} listed show(s)")

        now = la_now()
        seen = set()
        detail_fetches = 0
        for item in items:
            link = item.select_one('h3.title a[href]')
            title = self.clean_text(link.get_text(' ')) if link else ''
            if not link or not title:
                continue
            url = self.normalize_url(link['href'], self.BASE_URL)
            if 'private-event' in url or title.upper() == 'PRIVATE EVENT':
                self.log(f"  - skipping private event '{title}'")
                continue

            date_el = item.select_one('.date')
            day = parse_yearless_date(date_el.get_text(' ') if date_el else '')
            if not day:
                self.log(f"  - skipping '{title}': no usable date ({date_el.get_text(' ').strip() if date_el else 'none'})")
                continue
            if url in seen:
                continue
            seen.add(url)

            if detail_fetches >= self.MAX_DETAIL_FETCHES or time_module.monotonic() >= self._deadline:
                self.log(f"  - skipping '{title}': detail fetch cap or time budget reached")
                continue
            detail_fetches += 1
            start, doors = self._detail_times(url)
            if not start:
                # No "Event Starts" line: the doors time is the earliest stated
                # time, as Teragram and 1720 store it.
                doors_time = parse_time_range(doors, default_pm=False) if doors else None
                if not doors_time:
                    self.log(f"  - skipping '{title}': no start or doors time on its page")
                    continue
                start = doors_time[0]

            when = datetime.combine(day, start)
            if when < now:
                continue

            tagline = item.select_one('h4.tagline')
            parts = []
            tag = self.clean_text(tagline.get_text(' ')) if tagline else ''
            if tag:
                acts = re.sub(r'^(?:with|w/)\s+', '', tag, flags=re.IGNORECASE)
                # A tour name is shown as is; anything else names support acts.
                parts.append(tag if re.search(r'\btour\b', tag, re.IGNORECASE) else f"With {acts}")
            if doors:
                parts.append(f"Doors {doors}")

            ticket = item.select_one('.buttons a.tickets')
            sold_out = bool(ticket and 'sold out' in ticket.get_text(' ').lower())
            img = item.select_one('.thumb img')

            event = self.create_event(
                title=title,
                description='. '.join(parts),
                venue_name=self.VENUE_NAME,
                address=self.VENUE_ADDRESS,
                event_date=when,
                url=url,
                image_url=img['src'] if img and img.get('src') else '',
                category='Music',
                price=None,
                price_note='Sold out' if sold_out else '',
                latitude=self.VENUE_LAT,
                longitude=self.VENUE_LNG,
            )
            if event:
                events.append(event)
                self.log(f"  ✓ {when:%Y-%m-%d %H:%M} {title}")

        self.log(f"Scraped {len(events)} upcoming show(s)")
        return events

    def _detail_times(self, url: str):
        """(start time, doors text) from a show's page; (None, '') if absent."""
        html = self.fetch_page(url, retry=1)
        if not html:
            return None, ''
        soup = self.parse_html(html)
        start_el = soup.select_one('li.sidebar_event_starts span')
        parsed = parse_time_range(start_el.get_text(' ') if start_el else '', default_pm=False)
        doors_el = soup.select_one('li.sidebar_doors_open span')
        doors = re.sub(r'\s+', ' ', doors_el.get_text(' ')).strip() if doors_el else ''
        return (parsed[0] if parsed else None), doors
