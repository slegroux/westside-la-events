"""
Scraper for The Smell (all-ages DIY venue, downtown LA).
Source: https://www.thesmell.org/events

A "beyond the Westside" source: 247 S Main St is outside the coverage box, so
REGION opts it into the separate tab and its events are validated against LA
County instead.

The site is a Squarespace events collection, so the parsing is shared with
``SquarespaceEventsScraper``. What is specific to The Smell: every item is
titled with its date ("Friday, December 4, 2026") and the lineup lives in the
excerpt, one act per paragraph, followed by a show time, a price line and an
"Advance tickets available here." line. We use the first act as the title (the
headliner), put the presenter line ("Pablo House presents...") and the other acts
in the description, and read the price from its line. Squarespace's own items
sometimes share a slug, so each URL gets a ``#YYYY-MM-DD`` fragment to keep
every date distinct.
"""
import re
from typing import Optional

from .squarespace_events import SquarespaceEventsScraper
from src.data.models import Event


class TheSmellScraper(SquarespaceEventsScraper):
    """Scraper for The Smell's Squarespace events collection."""

    REGION = 'beyond'

    SOURCE_NAME = 'The Smell'
    COLLECTION_URL = 'https://www.thesmell.org/events'
    VENUE_NAME = 'The Smell'
    VENUE_ADDRESS = '247 S Main St, Los Angeles, CA 90012'
    VENUE_LAT = 34.0503697
    VENUE_LNG = -118.2452292
    CATEGORY = 'Music'

    # A labelled show time; otherwise the unlabelled "8:00 pm" line is used.
    SHOW_TIME_RE = re.compile(r'\bshow(?:\s*time)?\s*(?:at|:)?\s*(\d{1,2}(?::\d{2})?\s*[ap]m)', re.I)

    _ZERO_WIDTH_RE = re.compile('[​‌‍﻿]')
    _PRESENTS_RE = re.compile(r'\bpresents?\W*$', re.I)
    _PRICE_LINE_RE = re.compile(r'\$\s*\d|^(?:free|no cover|donations?|sold out)\b', re.I)
    _TICKETS_RE = re.compile(r'\btickets?\b', re.I)
    _MONEY_RE = re.compile(r'\$\s*(\d+(?:\.\d{1,2})?)')
    _FREE_RE = re.compile(r'^(?:free|no cover)\b', re.I)
    _SOLD_OUT_RE = re.compile(r'\bsold out\b', re.I)

    def _parse_item(self, item: dict) -> Optional[Event]:
        acts, presenter, price_lines = [], [], []
        for line in self._excerpt_lines(item.get('excerpt') or ''):
            line = ' '.join(self._ZERO_WIDTH_RE.sub('', line).split())
            if not line or self._TIMES_ONLY_RE.match(line):
                continue
            if self._PRICE_LINE_RE.search(line):
                price_lines.append(line)
            elif self._TICKETS_RE.search(line):
                continue
            elif self._PRESENTS_RE.search(line):
                presenter.append(line)
            else:
                acts.append(line)

        if not acts:
            self.log(f"  - skipping '{item.get('title')}': no lineup in the excerpt")
            return None

        event = super()._parse_item({**item, 'title': acts[0]})
        if not event:
            return None

        parts = list(presenter)
        if len(acts) > 1:
            parts.append(f"With {', '.join(acts[1:])}.")
        event.description = ' '.join(parts)
        event.url = f"{event.url}#{event.event_date:%Y-%m-%d}"
        self._apply_price(event, ' '.join(price_lines))
        return event

    def _apply_price(self, event: Event, text: str) -> None:
        if self._SOLD_OUT_RE.search(text):
            event.price, event.price_note = None, 'Sold out'
            return
        amounts = [float(a) for a in self._MONEY_RE.findall(text)]
        if amounts:
            low, high = min(amounts), max(amounts)
            event.price = low
            event.price_note = f'${low:g}–${high:g}' if high > low else ''
        elif self._FREE_RE.match(text):
            event.is_free = True
