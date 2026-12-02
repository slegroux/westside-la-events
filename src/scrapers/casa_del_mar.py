"""
Scraper for live music in the Lobby Lounge at Hotel Casa del Mar (Santa Monica).
Source: https://www.hotelcasadelmar.com/dining/lobby-lounge/

The lounge page carries a server-rendered "Live Entertainment" calendar, about
two weeks ahead and updated weekly:

    <div class="calendar__list-item">
      <div class="calendar__date">December 2, Wednesday</div>
      <button class="calendar__info-item">
        <span class="calendar__info-time-item">6:30 PM</span> – <span ...>9:30 PM</span>
        <div class="calendar__info-value"><span>Alison Albrecht</span>...</div>
      </button>
      <div class="performer">... <img data-src=...> <p class="performer__description">

A day may list several sets (one button each). Dates carry no year; the stated
weekday must agree with the resolved date (see yearless.py). Each set gets its
own URL fragment, since all of them live on the one page. The hotel's other
happenings (happy hour, holiday market) come in through Visit Santa Monica.
"""
from datetime import datetime
from typing import List, Optional

from .base import BaseScraper
from .yearless import la_now, parse_time_range, parse_yearless_date
from src.data.models import Event


class CasaDelMarScraper(BaseScraper):
    """Scraper for the Casa del Mar Lobby Lounge live-music calendar."""

    VENUE_NAME = 'Hotel Casa del Mar Lobby Lounge'
    VENUE_ADDRESS = '1910 Ocean Way, Santa Monica, CA 90405'
    VENUE_LAT = 34.0064188
    VENUE_LNG = -118.4912658

    EVENTS_URL = 'https://www.hotelcasadelmar.com/dining/lobby-lounge/'

    def __init__(self):
        super().__init__('Hotel Casa del Mar')

    def scrape(self) -> List[Event]:
        self.log('Starting scrape...')
        events: List[Event] = []
        html = self.fetch_page(self.EVENTS_URL)
        if not html:
            self.log('Failed to fetch the Lobby Lounge page')
            return events

        days = self.parse_html(html).select('.calendar__list-item')
        self.log(f'Found {len(days)} calendar day(s)')
        now = la_now()
        seen = set()
        for day_el in days:
            try:
                for event in self._parse_day(day_el, now):
                    if event.url not in seen:
                        seen.add(event.url)
                        events.append(event)
            except Exception as e:  # one malformed day must not lose the rest
                self.log(f'  - skipping a calendar day: {e}')

        self.log(f'Scraped {len(events)} upcoming set(s)')
        return events

    def _parse_day(self, day_el, now: datetime) -> List[Event]:
        date_el = day_el.select_one('.calendar__date')
        date_text = self.clean_text(date_el.get_text(' ')) if date_el else ''
        day = parse_yearless_date(date_text)
        if not day:
            self.log(f"  - skipping '{date_text}': date not usable (past, too far ahead or weekday mismatch)")
            return []

        events = []
        for item in day_el.select('.calendar__info-item'):
            event = self._parse_set(item, day, now)
            if event:
                events.append(event)
        return events

    def _parse_set(self, item, day, now: datetime) -> Optional[Event]:
        name_el = item.select_one('.calendar__info-value span')
        performer = self.clean_text(name_el.get_text(' ')) if name_el else ''
        if not performer:
            return None

        times = [self.clean_text(t.get_text(' ')) for t in item.select('.calendar__info-time-item')]
        start = parse_time_range(times[0], default_pm=False) if times else None
        if not start:
            self.log(f"  - skipping '{performer}' on {day}: no time listed")
            return None
        when = datetime.combine(day, start[0])
        end_t = parse_time_range(times[1], default_pm=False) if len(times) > 1 else None
        end = datetime.combine(day, end_t[0]) if end_t and end_t[0] > start[0] else None
        if (end or when) < now:
            return None

        # The performer's bio and photo sit in the popup right after the button.
        popup = item.find_next_sibling(class_='performer')
        bio_el = popup.select_one('.performer__description') if popup else None
        bio = self.clean_text(bio_el.get_text(' ')) if bio_el else ''
        img = popup.select_one('img.performer__photo') if popup else None
        image_url = (img.get('data-src') or img.get('src') or '') if img else ''
        if image_url.startswith('data:'):
            image_url = ''

        description = 'Live music in the Lobby Lounge at Hotel Casa del Mar.'
        if bio:
            description = f'{description} {bio}'
        return self.create_event(
            title=performer,
            description=description,
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=when,
            end_date=end,
            url=f'{self.EVENTS_URL}#{when:%Y-%m-%dT%H:%M}',
            image_url=image_url,
            category='Music',
            price=None,
            price_note='',
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )
