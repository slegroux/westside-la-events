"""
Scraper for The Broad (downtown LA).
Source: https://www.thebroad.org/events

Drupal server HTML: each event is an ``a.card-main`` with a title and one date
line per occurrence ("Saturday, Dec 05, 2026 | 12:00 pm - 6:00 pm"). A series
such as a monthly performance lists several dates under one title, and every
occurrence links to the same page, so each gets its own ``#YYYY-MM-DD`` fragment
URL, or consecutive dates would merge into one event on insert.

The Broad is downtown, outside the Westside box, so REGION puts it in the beyond tab.
"""
from typing import List

from .museum_common import MuseumScraper, parse_dates, parse_times
from .museum_exhibitions import Exhibitions, with_exhibitions
from src.data.models import Event


@with_exhibitions(Exhibitions(
    urls=('https://www.thebroad.org/art',),
    card='a.card-main[href*="-exhibitions/"]', title='.card-main__heading', detail='body',
    venue=('The Broad', '221 S Grand Ave, Los Angeles, CA 90012', 34.0543, -118.2501),
))
class TheBroadScraper(MuseumScraper):
    """Scraper for The Broad's events."""

    REGION = 'beyond'

    BASE_URL = 'https://www.thebroad.org'
    EVENTS_URL = 'https://www.thebroad.org/events'

    VENUE_NAME = 'The Broad'
    VENUE_ADDRESS = '221 S Grand Ave, Los Angeles, CA 90012'
    VENUE_LAT = 34.0543
    VENUE_LNG = -118.2501

    def __init__(self):
        super().__init__('The Broad')

    def scrape(self) -> List[Event]:
        self.log("Starting The Broad scrape...")
        self._start_budget()
        html = self.fetch_page(self.EVENTS_URL, retry=2)
        if not html:
            self.log("Failed to fetch The Broad events page")
            return []

        cards = self.parse_html(html).select('a.card-main')
        events: List[Event] = []
        seen = set()
        past = undated = 0
        for card in cards:
            title_el = card.select_one('.card-main__heading')
            title = self.clean_text(title_el.get_text(' ')) if title_el else ''
            if not title:
                continue
            url = self.normalize_url(card.get('href', ''), self.BASE_URL)
            img = card.select_one('img')
            image_url = self.normalize_url(img['src'], self.BASE_URL) if img and img.get('src') else ''

            # One <p> can hold several dates separated by line breaks.
            date_block = card.select_one('.card-main__date')
            lines = date_block.get_text('\n').split('\n') if date_block else []
            for line in lines:
                text = self.clean_text(line)
                if not text:
                    continue
                dates = parse_dates(text)
                if not dates:
                    undated += 1
                    self.log(f"Skipping undated line for '{title}': {text!r}")
                    continue
                clock, _ = parse_times(text)
                start = self.combine(dates[0], clock)
                if not self.is_upcoming(start, has_time=clock is not None):
                    past += 1
                    continue
                occurrence_url = f"{url}#{start:%Y-%m-%d}"
                if occurrence_url in seen:
                    continue
                seen.add(occurrence_url)
                event = self.make_event(
                    title=title, start=start, url=occurrence_url, image_url=image_url,
                )
                if event:
                    events.append(event)

        self.log(f"{len(cards)} card(s): kept {len(events)} date(s), {past} past, {undated} undated")
        return events
