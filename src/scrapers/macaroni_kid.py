"""
Scraper for Macaroni Kid Santa Monica (kids' and family events).
Source: https://santamonica.macaronikid.com/events

The page is a Yodel events widget. Its first page of events is embedded in the
HTML as ``data-initial-state`` JSON; later pages come from the widget's own
public endpoint, ``events.yodel.today/api/widget/<id>/events?page=N&pageCursor=C``,
which needs no key or cookie. Each event has real ISO instants (UTC), its place
name and address with coordinates, a link to the organiser's own page, and a
price range.

Macaroni Kid is an aggregator, so items held at venues this app already scrapes
directly are skipped (``SKIP_ORGANISERS``, logged per item). Items with no venue
("Multiple Organizations"), cancelled items and past ones are skipped too. What
is left is mostly Los Angeles Public Library branch programmes (the library's own
site blocks scrapers), Palisades Village and local schools; create_event keeps
only those whose venue is on the Westside.

A multi-day item is stored date-only; a one-day item keeps its clock, or none
when the source flags it date-only (see family_common).
"""
import json
import re
import time
from datetime import datetime, timedelta
from typing import List, Optional

from .base import BaseScraper, LA_TZ
from .family_common import is_over, la_naive_from_iso, span
from src.data.models import Event

# Venues with their own scraper (or one planned in the same batch). Matched
# case-insensitively against the item's organiser name.
SKIP_ORGANISERS = (
    'skirball',                # skirball.py
    'santa monica playhouse',  # Santa Monica Playhouse (Tockify) scraper
    'la county library',       # LA County Library (Communico) scraper
    'getty',                   # getty_center.py, getty_villa.py
    'the crow',                # the_crow.py
)

# Organiser names that name no place.
GENERIC_ORGANISERS = ('group', 'multiple organizations')


class MacaroniKidSantaMonicaScraper(BaseScraper):
    """Scraper for Macaroni Kid Santa Monica."""

    SOURCE_NAME = 'Macaroni Kid Santa Monica'
    PAGE_URL = 'https://santamonica.macaronikid.com/events'
    API_URL = 'https://events.yodel.today/api/widget/{widget_id}/events'

    MAX_PAGES = 6            # the first page covers about three days
    HORIZON_DAYS = 28        # stop paging once events are this far out
    BUDGET_SECONDS = 60

    def __init__(self):
        super().__init__(self.SOURCE_NAME)
        self.base_url = self.PAGE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Macaroni Kid Santa Monica...")
        html = self.fetch_page(self.PAGE_URL)
        if not html:
            self.log("Failed to fetch the events page")
            return []
        script = self.parse_html(html).select_one('script[data-initial-state]')
        try:
            state = json.loads(script['data-initial-state'])
            widget_id = script['data-widget-id']
        except (TypeError, KeyError, ValueError):
            self.log("No embedded event data on the page (layout changed?); returning no events")
            return []

        deadline = time.monotonic() + self.BUDGET_SECONDS
        horizon = datetime.now(LA_TZ).replace(tzinfo=None) + timedelta(days=self.HORIZON_DAYS)
        raw_events = list(state.get('events') or [])
        page = 1
        while (state.get('hasMore') and state.get('nextPageCursor') and page < self.MAX_PAGES
               and time.monotonic() < deadline and not self._past_horizon(raw_events, horizon)):
            page += 1
            state = self.fetch_json(
                f"{self.API_URL.format(widget_id=widget_id)}?page={page}&pageCursor={state['nextPageCursor']}",
                method='GET') or {}
            raw_events.extend(state.get('events') or [])

        events, seen = [], set()
        dropped = {'skip-list': 0, 'no venue': 0, 'cancelled': 0, 'undated': 0, 'past': 0}
        for raw in raw_events:
            event = self._parse_event(raw, dropped)
            if event and event.url not in seen:
                seen.add(event.url)
                events.append(event)
        self.log(f"Scraped {len(events)} event(s) from {len(raw_events)} item(s) "
                 f"over {page} page(s); dropped {dropped}")
        return events

    @staticmethod
    def _past_horizon(raw_events: list, horizon: datetime) -> bool:
        last = la_naive_from_iso(((raw_events[-1].get('dateTime') or {}).get('start_dt')) or '') if raw_events else None
        return bool(last and last > horizon)

    def _parse_event(self, raw: dict, dropped: dict) -> Optional[Event]:
        content = raw.get('content') or {}
        title = self.clean_text(content.get('event_name'))
        if not title:
            return None
        organiser = self.clean_text((raw.get('organizer') or {}).get('organization_name'))
        if any(name in organiser.lower() for name in SKIP_ORGANISERS):
            self.log(f"  - skipping '{title}': {organiser} is scraped directly")
            dropped['skip-list'] += 1
            return None
        if raw.get('cancelled'):
            dropped['cancelled'] += 1
            return None
        location = raw.get('location') or {}
        coords = (location.get('geolocation') or {}).get('coordinates') or []
        if not location.get('full') or len(coords) != 2 or raw.get('is_location_masked'):
            self.log(f"  - skipping '{title}': no venue address")
            dropped['no venue'] += 1
            return None

        when = raw.get('dateTime') or {}
        start_dt = la_naive_from_iso(when.get('start_dt'))
        if start_dt is None:
            dropped['undated'] += 1
            return None
        end_dt = la_naive_from_iso(when.get('end_dt')) if when.get('end_dt') and not when.get('isEndDateMissing') else None
        has_clock = not (when.get('dateOnly') or when.get('all_day'))
        end_day = end_dt.date() if end_dt else None
        start, end = span(
            start_dt.date(), end_day,
            (start_dt.hour, start_dt.minute) if has_clock else None,
            (end_dt.hour, end_dt.minute) if has_clock and end_dt else None)
        if is_over(start, end, has_time=has_clock):
            dropped['past'] += 1
            return None

        # Items with no single organiser say "Group"; the street address names the place.
        venue_name = (location['full'].split(',')[0] if organiser.lower() in GENERIC_ORGANISERS or not organiser
                      else organiser)
        is_free, price, price_note = self._price(raw.get('pricing') or {})
        return self.create_event(
            title=title,
            description=self._text(content.get('description'))[:600],
            venue_name=venue_name,
            address=location['full'],
            event_date=start,
            end_date=end,
            url=self._url(raw, content, start),
            image_url=(content.get('media') or {}).get('final_image_url') or '',
            category='Family',
            price=price,
            is_free=is_free,
            price_note=price_note,
            latitude=coords[1],
            longitude=coords[0],
        )

    def _text(self, html: Optional[str]) -> str:
        return self.clean_text(self.parse_html(html or '').get_text(' ', strip=True)) if html else ''

    def _url(self, raw: dict, content: dict, start: datetime) -> str:
        site = next((u.get('value') for u in content.get('urls') or []
                     if u.get('type') == 'website' and u.get('value')), '')
        base = site or f"{self.PAGE_URL}?yodelEventId={raw.get('event_id') or raw.get('_id')}"
        if 'eventbrite.com/e/' in base:
            return base  # a ticket page is one dated event, and it merges with the Eventbrite listing
        # One link can cover every date of a series, so each date gets its own.
        return f"{base}#{start.strftime('%Y-%m-%dT%H:%M')}"

    @staticmethod
    def _price(pricing: dict):
        """(is_free, price, price_note) from a Yodel pricing block."""
        low, high = pricing.get('amount_min'), pricing.get('amount_max')
        if pricing.get('is_free') or (low == 0 and not high):
            return True, None, ''
        if not isinstance(low, (int, float)):
            return False, None, ''
        money = lambda v: re.sub(r'\.00$', '', f'${v:,.2f}')
        note = money(low) if not isinstance(high, (int, float)) or high == low else f'{money(low)}–{money(high)}'
        return False, float(low), note
