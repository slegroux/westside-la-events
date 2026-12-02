"""
Scraper for Lodge Room (Highland Park music venue).
Source: https://www.lodgeroomhlp.com/

A "beyond the Westside" source: 104 N Avenue 56 is outside the coverage box, so
REGION opts it into the separate tab and its events are validated against LA
County instead.

The home page is a WordPress site running the Tessera (Eventim) plugin. Every
show is a ``tessera-show-card``, and each card is preceded by an inline
``eventObjects.push({...})`` script holding the same show as a JSON object
(id, "MM/DD/YYYY h:mm am" show time, doors time, headliners, support acts, link
and image). We read that structured array, not the card markup. The page lists
the whole season in one response, so there is no pagination to follow.

The site publishes no ticket prices, so ``price_note`` stays empty. Cards whose
title says CANCELLED or POSTPONED are dropped.
"""
import html as html_lib
import json
import re
from datetime import datetime
from typing import List, Optional

from .base import BaseScraper
from .weekly import la_now
from src.data.models import Event


class LodgeRoomScraper(BaseScraper):
    """Scraper for Lodge Room's show list (Tessera ``eventObjects`` array)."""

    REGION = 'beyond'

    SOURCE_NAME = 'Lodge Room'
    HOME_URL = 'https://www.lodgeroomhlp.com/'
    VENUE_NAME = 'Lodge Room'
    VENUE_ADDRESS = '104 N Avenue 56, Los Angeles, CA 90042'
    VENUE_LAT = 34.1091277
    VENUE_LNG = -118.1945781

    # One show per push; the object holds only flat strings and string arrays,
    # so the first "})" ends it.
    _PUSH_RE = re.compile(r'eventObjects\.push\(\s*(\{.*?\})\s*\)\s*;', re.S)
    _CANCELLED_RE = re.compile(r'\b(?:cancel+ed|postponed)\b', re.I)

    def __init__(self):
        super().__init__(self.SOURCE_NAME)
        self.base_url = self.HOME_URL

    def scrape(self) -> List[Event]:
        self.log(f"Starting scrape of {self.SOURCE_NAME}...")
        page = self.fetch_page(self.HOME_URL)
        if not page:
            self.log("Failed to fetch the Lodge Room home page")
            return []

        pushes = self._PUSH_RE.findall(page)
        if not pushes:
            self.log("No eventObjects array found; returning no events")
            return []

        now = la_now()
        events: List[Event] = []
        seen = set()
        for raw in pushes:
            try:
                event = self._parse_show(json.loads(raw))
            except Exception as e:
                self.log(f"  x error parsing a show: {e}")
                continue
            if not event:
                continue
            if event.event_date < now:
                continue
            if event.url in seen:
                # One page for several dates: keep each date distinct.
                event.url = f"{event.url}#{event.event_date:%Y-%m-%dT%H:%M}"
            seen.add(event.url)
            events.append(event)

        self.log(f"Scraped {len(events)} upcoming event(s) from {len(pushes)} show(s)")
        return events

    def _parse_show(self, show: dict) -> Optional[Event]:
        artists = [self._text(a) for a in show.get('mainArtist') or []]
        title = ' + '.join(a for a in artists if a)
        if not title:
            return None
        if self._CANCELLED_RE.search(title):
            self.log(f"  - skipping cancelled/postponed show '{title}'")
            return None

        try:
            start = datetime.strptime(
                ' '.join(str(show.get('eventDate') or '').split()), '%m/%d/%Y %I:%M %p')
        except ValueError:
            self.log(f"  - skipping undated show '{title}' ({show.get('eventDate')!r})")
            return None

        support = [self._text(a) for a in show.get('additionalArtists') or []]
        support = [a for a in support if a]
        parts = []
        if support:
            parts.append(f"With {', '.join(support)}.")
        doors = self._text(show.get('doors') or '')
        if doors:
            parts.append(f"Doors {doors}.")
        info = self._text(show.get('additionalInformation') or '')
        if info:
            parts.append(info)

        return self.create_event(
            title=title,
            description=' '.join(parts),
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            url=(show.get('link') or '').strip() or self.HOME_URL,
            image_url=(show.get('image') or '').strip(),
            category='Music',
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    def _text(self, value) -> str:
        return self.clean_text(html_lib.unescape(str(value or '')))
