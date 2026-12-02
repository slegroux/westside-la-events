"""
Scraper for TreePeople's Coldwater Canyon Park events.
Source: https://treepeople.org/events/

A hand-edited WordPress page: each event is an ``article.tp-c-event`` with a
title (``h2``), an optional "presented by" line, a description, a date line
("Friday, December 18, 2026"), a time line ("7:00 pm") and a ticket or RSVP link.
Events are held at the TreePeople headquarters in the Coldwater Canyon Park
amphitheatre (Moonlight Hikes, concerts, screenings). Online programmes
(webinars) are dropped and logged. An article with no readable date is skipped.
"""
import re
from datetime import datetime

from .family_common import span
from .museum_common import MuseumScraper, parse_times

_FULL_DATE_RE = re.compile(r'([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})')
_ONLINE_RE = re.compile(r'\b(?:webinar|zoom|livestream(?:ed)?|virtual\s+event)\b', re.I)


class TreePeopleScraper(MuseumScraper):
    """Scraper for TreePeople events."""

    SOURCE_NAME = 'TreePeople'
    EVENTS_URL = 'https://treepeople.org/events/'

    VENUE_NAME = 'TreePeople Coldwater Canyon Park'
    VENUE_ADDRESS = '12601 Mulholland Dr, Los Angeles, CA 90210'
    VENUE_LAT = 34.1280
    VENUE_LNG = -118.4065

    def __init__(self):
        super().__init__(self.SOURCE_NAME)
        self.base_url = self.EVENTS_URL

    def scrape(self):
        self.log("Starting scrape of TreePeople...")
        html = self.fetch_page(self.EVENTS_URL)
        if not html:
            self.log("Failed to fetch the events page")
            return []
        articles = self.parse_html(html).select('article.tp-c-event')
        if not articles:
            self.log("No upcoming events on the page; returning no events")
            return []
        events = []
        for article in articles:
            event = self._parse_article(article)
            if event:
                events.append(event)
        self.log(f"Scraped {len(events)} upcoming event(s) from {len(articles)} article(s)")
        return events

    def _parse_article(self, article):
        heading = article.select_one('h2')
        title = self.clean_text(heading.get_text(' ', strip=True)) if heading else ''
        if not title:
            return None
        date_el, time_el = article.select_one('.date'), article.select_one('.time')
        link = article.select_one('a.u-url')
        info = self.clean_text(article.get_text(' ', strip=True))
        if _ONLINE_RE.search(f"{info} {link.get('href', '') if link else ''}"):
            self.log(f"  - dropping '{title}': online programme")
            return None
        m = _FULL_DATE_RE.search(date_el.get_text(' ', strip=True) if date_el else '')
        try:
            day = datetime.strptime(' '.join(m.groups()), '%B %d %Y').date() if m else None
        except ValueError:
            day = None
        if day is None:
            self.log(f"  - skipping '{title}': no readable date")
            return None
        clock, end_clock = parse_times(time_el.get_text(' ', strip=True) if time_el else '')
        start, end = span(day, None, clock, end_clock)
        if not self.is_upcoming(start, end, has_time=clock is not None):
            return None
        for part in article.select('h2, .p-name-presented, .date-time-container'):
            part.decompose()
        info_el = article.select_one('.info')
        body = self.clean_text(info_el.get_text(' ', strip=True)) if info_el else ''
        image = article.select_one('img')
        return self.make_event(
            title, start, self._url(link.get('href') if link else '', day),
            end=end,
            description=body[:600],
            image_url=(image.get('src') or '') if image else '',
        )

    def _url(self, href: str, day) -> str:
        # The ticket link has no page of its own per show; the day keeps a
        # later show that reuses the same form distinct.
        return f"{href or self.EVENTS_URL}#{day.isoformat()}"
