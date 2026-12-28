"""
Scrapers for the Getty Center and the Getty Villa.
Source: https://www.getty.edu/calendar/ and https://www.getty.edu/exhibitions/

Both pages are filled in by the browser and mix the two museums, so each
scraper renders them and keeps the cards for its own location. (The older
/visit/calendar/ address still answers, with a page last updated in 2025.)

A calendar card gives an event's next date with its year; the time is on the
event's own page, which is server HTML. Tours with no date ("Daily", "Select
Fridays") are skipped, as are online and off-site events. Upcoming exhibitions
are calendar cards too; their dates come from the exhibitions page's JSON-LD,
which is a day off from the card for some shows and has closing days it lacks.
"""
import json
import re
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

from .museum_common import MuseumScraper, parse_dates, parse_times
from .museum_exhibitions import Exhibitions, collect_exhibitions
from src.data.models import Event


class _GettyScraper(MuseumScraper):
    CALENDAR_URL = 'https://www.getty.edu/calendar/'
    EXHIBITIONS_URL = 'https://www.getty.edu/exhibitions/'
    MAX_DETAILS = 20

    def __init__(self):
        super().__init__(self.VENUE_NAME)

    def scrape(self) -> List[Event]:
        self.log(f"Starting scrape of {self.VENUE_NAME}...")
        self._start_budget()
        events = collect_exhibitions(self, Exhibitions(
            urls=(self.EXHIBITIONS_URL,), card='section.m-post', title='.m-post__title', js=True, free=True,
            venue=(self.VENUE_NAME, self.VENUE_ADDRESS, self.VENUE_LAT, self.VENUE_LNG),
            keep=lambda text: self.VENUE_NAME in text))

        runs, listed = self._exhibition_runs(), {e.url for e in events}
        html = self.fetch_page_js(self.CALENDAR_URL, wait_selector='.m-event-card')
        cards = self.parse_html(html).select('.m-event-card') if html else []
        details = 0
        for card in cards:
            if details >= self.MAX_DETAILS or self._over_budget():
                self.log("  - stopping early, keeping what was collected")
                break
            event = self._parse_card(card, runs)
            if event and event.url not in listed:
                details += 1
                events.append(event)
        self.log(f"Scraped {len(events)} event(s) from {len(cards)} calendar card(s) and the exhibitions page")
        return events

    def _exhibition_runs(self) -> Dict[str, Tuple[date, date]]:
        html = self.fetch_page(self.EXHIBITIONS_URL, retry=2)
        runs = {}
        for tag in (self.parse_html(html).select('script[type="application/ld+json"]') if html else []):
            try:
                page = json.loads(tag.get_text())
                for listing in page.get('mainEntity') or []:
                    for show in listing.get('itemListElement') or []:
                        runs[show['url']] = tuple(
                            datetime.strptime(show[k][:10], '%Y-%m-%d').date() for k in ('startDate', 'endDate'))
            except (AttributeError, KeyError, TypeError, ValueError) as e:
                self.log(f"  - unreadable exhibition data: {e}")
        return runs

    def _parse_card(self, card, runs: Dict[str, Tuple[date, date]]) -> Optional[Event]:
        def text(selector):
            node = card.select_one(selector)
            return self.clean_text(node.get_text(' ')) if node else ''

        link = card.select_one('a[href]')
        dates = parse_dates(text('.m-event-card__main-date'))
        if not (link and dates and text('.m-event-card__meta--secondary').startswith(self.VENUE_NAME)):
            return None
        is_show = '/exhibitions/' in link['href']
        if is_show:
            dates = runs.get(link['href'], dates)
            clock = end_clock = None
            about = ''
        else:
            clock, end_clock, about = self._details(link['href'])
        start = self.combine(dates[0], clock)
        end = self.combine(dates[1] or dates[0], end_clock) if dates[1] or end_clock else None
        if not self.is_upcoming(start, end if dates[1] else None, has_time=clock is not None):
            return None
        cost = text('.m-event-card__cost_text')
        price = re.match(r'\$(\d+(?:\.\d\d)?)', cost)
        image = card.find('img')
        return self.make_event(
            title=text('.m-event-card__title').split(' | ')[0],  # the rest repeats it in Spanish
            start=start, end=end, url=link['href'], description=about,
            image_url=(image.get('src') or '') if image else '',
            is_free=cost == 'Free', price=float(price.group(1)) if price else None,
            price_note='' if cost == 'Free' else cost,
            category='Art' if is_show else '')

    def _details(self, url: str):
        """(start clock, end clock, description) from the event's own page."""
        page = self.fetch_page(url, retry=1)
        main = self.parse_html(page).select_one('main') if page else None
        if not main:
            return None, None, ''
        for tag in main(['script', 'style']):
            tag.decompose()
        body = self.clean_text(main.get_text(' '))
        facts, _, about = body.partition(' About ')
        start, end = parse_times(facts)
        return start, end, about.split(' Event Categories')[0][:1000]


class GettyCenterScraper(_GettyScraper):
    VENUE_NAME = 'Getty Center'
    VENUE_ADDRESS = '1200 Getty Center Dr, Los Angeles, CA 90049'
    VENUE_LAT, VENUE_LNG = 34.0780, -118.4741


class GettyVillaScraper(_GettyScraper):
    VENUE_NAME = 'Getty Villa'
    VENUE_ADDRESS = '17985 Pacific Coast Hwy, Pacific Palisades, CA 90272'
    VENUE_LAT, VENUE_LNG = 34.0453, -118.5650
