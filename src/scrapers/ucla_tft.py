"""
Scraper for UCLA School of Theater, Film and Television public productions.
Source: https://www.tft.ucla.edu/events/ (WordPress; RSS at /events/feed/)

The RSS feed lists each production (title, link, blurb). A production's own page
prints every showtime ("March 5, 2027" / "8:00 PM") in its hero block, plus the
hall and, for some, "Free". Each showtime becomes one event. Productions with
no showtimes yet are skipped, and showtimes left over from a previous year's run
fall away as past events.
"""
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import List

from .theater_runs import TheaterScraper, parse_clock
from src.data.models import Event


class UCLATheaterFilmTVScraper(TheaterScraper):
    """Student and faculty productions at UCLA's Macgowan Hall complex."""

    VENUE_NAME = 'UCLA School of Theater, Film and Television'
    VENUE_ADDRESS = 'Macgowan Hall, UCLA, Los Angeles, CA 90095'
    VENUE_LAT = 34.0758329
    VENUE_LNG = -118.439295
    MAX_PRODUCTIONS = 20

    def __init__(self):
        super().__init__('UCLA School of Theater, Film & TV')
        self.base_url = 'https://www.tft.ucla.edu'
        self.feed_url = f'{self.base_url}/events/feed/'

    def scrape(self) -> List[Event]:
        self.log("Starting scrape...")
        feed = self.fetch_page(self.feed_url)
        if not feed:
            self.log("Failed to fetch the events feed")
            return []
        items = self.parse_feed(feed)
        self.log(f"{len(items)} production(s) in the feed")
        events: List[Event] = []
        for title, url, blurb in items[:self.MAX_PRODUCTIONS]:
            page = self.fetch_page(url)
            if page:
                events.extend(self.parse_production(title, url, blurb, page))
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def parse_feed(self, xml_text: str):
        try:
            root = ET.fromstring(xml_text.strip())
        except ET.ParseError as e:
            self.log(f"Feed is not valid XML: {e}")
            return []
        items = []
        for item in root.iter('item'):
            title = self.clean_text(item.findtext('title'))
            link = (item.findtext('link') or '').strip()
            blurb = self.parse_html(item.findtext('description') or '').find('p')
            if title and link:
                items.append((title, link, self.clean_text(blurb.get_text(' ')) if blurb else ''))
        return items

    def parse_production(self, title: str, url: str, blurb: str, html: str) -> List[Event]:
        soup = self.parse_html(html)
        hero = soup.select_one('.event-hero')
        if not hero:
            self.log(f"  - no event hero: {title}")
            return []
        shows: List[datetime] = []
        for st in hero.select('.event-hero__showtime'):
            d = st.select_one('.event-hero__showtime-date')
            t = st.select_one('.event-hero__showtime-time')
            try:
                day = datetime.strptime(self.clean_text(d.get_text()), '%B %d, %Y')
            except (AttributeError, ValueError):
                continue
            hm = parse_clock(t.get_text()) if t else None
            shows.append(day.replace(hour=hm[0], minute=hm[1]) if hm else day)
        if not shows:
            self.log(f"  - no showtimes yet: {title}")
            return []
        meta = [self.clean_text(m.get_text(' ')) for m in hero.select('.event-hero__meta-item')]
        hall = next((m for m in meta if m and m.lower() != 'free'), '')
        return self.run_events(
            title, url, min(shows).date(), max(shows).date(), description=blurb,
            performances=sorted(shows),
            is_free=any(m.lower() == 'free' for m in meta),
            venue_name=f"{hall}, UCLA" if hall else '',
        )
