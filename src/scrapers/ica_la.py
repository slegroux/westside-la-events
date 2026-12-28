"""
Scraper for the Institute of Contemporary Art, Los Angeles (ICA LA).
Source: https://www.theicala.org/en/calendar

Beyond the Westside (1717 E 7th St, Arts District). The calendar is server
HTML: one `.calendar__month` block per month, each holding `.calendar-event`
cards with a weekday, day number, start time and linked title. Cards carry no
year, so the date is the next occurrence of that month/day (see
next_occurrence). Cards badged "Offsite" are held elsewhere and are dropped.
"""
import re
from datetime import datetime
from typing import List, Optional

from .artlogic import _MONTHS
from .base import BaseScraper
from .beyond_galleries import BeyondGalleryMixin, apply_clock, next_occurrence
from .yearless import la_now
from .museum_exhibitions import Exhibitions, with_exhibitions
from src.data.models import Event


@with_exhibitions(Exhibitions(
    urls=('https://www.theicala.org/en/exhibitions',),
    card='.upcoming_exhibition--card-wrapper, .current_exhibition--card-wrapper',
    title='.info-card--title.title', date='.info-card--sub-title', detail='body', free=True,
    venue=('Institute of Contemporary Art, Los Angeles', '1717 E 7th St, Los Angeles, CA 90021', 34.0351641, -118.2356539),
))
class ICALAScraper(BeyondGalleryMixin, BaseScraper):
    """Scraper for ICA LA's public calendar."""

    VENUE_NAME = 'Institute of Contemporary Art, Los Angeles'
    VENUE_ADDRESS = '1717 E 7th St, Los Angeles, CA 90021'
    VENUE_LAT = 34.0351641
    VENUE_LNG = -118.2356539

    BASE_URL = 'https://www.theicala.org'
    CALENDAR_URL = f'{BASE_URL}/en/calendar'

    def __init__(self):
        super().__init__('ICA LA')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of ICA LA...")
        html = self.fetch_page(self.CALENDAR_URL)
        if not html:
            self.log("Failed to fetch the calendar")
            return []
        soup = self.parse_html(html)

        cards = []
        for month_block in soup.select('.calendar__month'):
            name = month_block.select_one('.calendar__month-name')
            month = _MONTHS.get((name.get_text(strip=True) if name else '')[:3].lower())
            if not month:
                self.log("  - month block without a recognisable month, skipping")
                continue
            for card in month_block.select('.calendar-event'):
                cards.append((month, card))
        if not cards:
            self.log("No calendar events found")
            return []

        # A series (tours, workshops) reuses one page for several days.
        hrefs = [self._href(card) for _, card in cards]
        repeated = {h for h in hrefs if h and hrefs.count(h) > 1}

        events: List[Event] = []
        seen = set()
        for month, card in cards:
            try:
                event = self._parse_card(month, card, repeated)
            except Exception as e:
                self.log(f"  x error parsing a calendar card: {e}")
                continue
            if event and event.url not in seen:
                seen.add(event.url)
                events.append(event)
        self.log(f"Scraped {len(events)} event(s)")
        return events

    def _href(self, card) -> str:
        link = card.select_one('.calendar-event__title a[href]')
        # The Spanish pages share the English ids; keep one URL per event.
        return self.normalize_url(link['href'], self.BASE_URL).replace('/es/', '/en/') if link else ''

    def _parse_card(self, month: int, card, repeated) -> Optional[Event]:
        title = self.clean_text(card.select_one('.calendar-event__title').get_text(' ')) \
            if card.select_one('.calendar-event__title') else ''
        if not title:
            return None
        badges = [self.clean_text(b.get_text(' ')) for b in card.select('.badges .badge')]
        if any(b.lower() == 'offsite' for b in badges):
            self.log(f"  - skipping offsite event: {title}")
            return None

        day_el = card.select_one('.calendar-event__day')
        day_text = self.clean_text(day_el.get_text(' ')) if day_el else ''
        if not day_text.isdigit():
            self.log(f"  - no day number, skipping: {title}")
            return None
        day = next_occurrence(month, int(day_text))
        if not day:
            self.log(f"  - date not within the coming months, skipping: {title} ({month}/{day_text})")
            return None

        time_el = card.select_one('.calendar-event__time')
        start, end, timed = apply_clock(
            datetime(day.year, day.month, day.day),
            self.clean_text(time_el.get_text(' ')) if time_el else '')
        now = la_now()
        # next_occurrence allows yesterday (a card can linger a day); drop it
        # once over: a timed event when it has ended, an untimed one after its day.
        if (end or start) < (now if timed else now.replace(hour=0, minute=0, second=0, microsecond=0)):
            return None

        url = self._href(card)
        if url in repeated:
            url = f'{url}#{day:%Y-%m-%d}'
        image = card.select_one('.calendar-event__image img')
        image_url = ''
        if image and image.get('srcset'):
            image_url = image['srcset'].split(',')[0].split()[0]

        kinds = ', '.join(dict.fromkeys(b for b in badges if b))
        description = f"{kinds} at the Institute of Contemporary Art, Los Angeles." if kinds else ''
        return self.gallery_event(
            title=title,
            description=description,
            event_date=start,
            end_date=end,
            url=url,
            image_url=image_url,
        )
