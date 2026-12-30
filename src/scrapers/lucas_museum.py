"""
Scraper for the Lucas Museum of Narrative Art (Exposition Park, opened Sep 2026).
Source: https://lucasmuseum.org/events and /press/inaugural-exhibitions

Programs: /events is server HTML, ten cards to a page under day headings
("Today", "Wed, Dec 30", no year). Nearly every card is the film program that
runs all day in each of the two theaters, every open day for a year ahead, so
only the first pages are read for it. Any other kind of program (talks, family
days) has its own `?types=` filter, listed on the page, and is read in full.
Members-only events are dropped. So are the holidays the museum says it is
closed, which the film program's listing doesn't skip.

Exhibitions: the site has no exhibitions page and prints no closing dates, only
announcements of what it opened with. Those are two cards, the Star Wars show
and the rest of the galleries, "on view since" opening day. A year on they can't
be trusted and are dropped. When the museum starts listing shows with dates,
replace this with `@with_exhibitions`.

Exposition Park is outside the Westside box, so REGION puts it in the beyond tab.
"""
import re
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

from .museum_common import _MONTH_NUM, MuseumScraper, next_occurrence, parse_times
from src.data.models import NO_CLOSING_DATE, Event

BASE = 'https://lucasmuseum.org'

OPENED = datetime(2026, 9, 22)


def is_holiday_closure(day: date) -> bool:
    """Thanksgiving, Christmas Day, New Year's Eve and New Year's Day."""
    thanksgiving = day.month == 11 and day.weekday() == 3 and 22 <= day.day <= 28
    return thanksgiving or (day.month, day.day) in ((12, 25), (12, 31), (1, 1))


def heading_day(text: str, today: Optional[date] = None) -> Optional[date]:
    """'Today', 'Tomorrow' or 'Wed, Dec 30' as a date."""
    today = today or date.today()
    word = text.strip().lower()
    if word in ('today', 'tomorrow'):
        return today + timedelta(days=word == 'tomorrow')
    m = re.search(r'\b([a-z]{3})[a-z]*\.?\s+(\d{1,2})\b', word)
    if not m or m.group(1) not in _MONTH_NUM:
        return None
    return next_occurrence(_MONTH_NUM[m.group(1)], int(m.group(2)), today)


class LucasMuseumScraper(MuseumScraper):
    REGION = 'beyond'

    EVENTS_URL = f'{BASE}/events'
    EXHIBITIONS_URL = f'{BASE}/press/inaugural-exhibitions'
    STAR_WARS_URL = f'{BASE}/press/inaugural-cinema-exhibition-star-wars-in-motion'
    FILM_PAGES = 3   # about two weeks
    TYPE_PAGES = 5

    VENUE_NAME = 'Lucas Museum of Narrative Art'
    VENUE_ADDRESS = 'One Lucas Plaza, Los Angeles, CA 90037'
    VENUE_LAT = 34.0158
    VENUE_LNG = -118.2907

    def __init__(self):
        super().__init__('Lucas Museum')
        self._details: Dict[str, dict] = {}

    def scrape(self) -> List[Event]:
        self.log("Starting Lucas Museum scrape...")
        self._start_budget()
        self._details = {}
        events: List[Event] = []
        for part in (self._exhibitions, self._programs):
            try:  # a failure in one leaves the other's events in place
                found = part()
            except Exception as e:
                self.log(f"  x {part.__name__.strip('_')} failed: {e}")
                continue
            self.log(f"Found {len(found)} from {part.__name__.strip('_')}")
            events += found
        return events

    # -- programs ---------------------------------------------------------

    def _programs(self) -> List[Event]:
        first = self.fetch_page(self.EVENTS_URL, retry=2)
        if not first:
            return []
        soup = self.parse_html(first)
        # Other kinds first: they are few, and must not be lost to the time budget.
        urls = [(f'{self.EVENTS_URL}?types={box["value"]}', self.TYPE_PAGES)
                for box in soup.select('input[name="types"][value]')
                if not re.search(r'film program|member', box.find_parent().get_text(' '), re.I)]
        urls.append((self.EVENTS_URL, self.FILM_PAGES))

        events, seen = [], set()
        for url, pages in urls:
            for page in range(1, pages + 1):
                if self._over_budget():
                    self.log("  - out of time, skipping the remaining programs")
                    return events
                if url == self.EVENTS_URL and page == 1:
                    listing = soup
                else:
                    html = self.fetch_page(f"{url}{'&' if '?' in url else '?'}page={page}", retry=1)
                    listing = self.parse_html(html) if html else None
                days = listing.select('ul[aria-labelledby="events"] > li') if listing else []
                if not days:
                    break
                for block in days:
                    heading = block.select_one('h2')
                    day = heading_day(heading.get_text()) if heading else None
                    if not day:
                        self.log(f"  - unreadable day heading: {heading and heading.get_text(strip=True)}")
                        continue
                    for card in block.select('article'):
                        event = self._parse_card(card, day)
                        if event and (event.url, event.event_date) not in seen:
                            seen.add((event.url, event.event_date))
                            events.append(event)
        return events

    def _parse_card(self, card, day: date) -> Optional[Event]:
        link, heading, label = card.select_one('a[href]'), card.select_one('h3'), card.select_one('span')
        if not (link and heading):
            return None
        title = self.clean_text(heading.get_text(' '))
        kind = self.clean_text(label.get_text(' ')) if label else ''
        is_film_program = kind.lower() == 'film program'
        if 'member' in kind.lower() or (is_film_program and is_holiday_closure(day)):
            return None

        clock, end_clock = parse_times(card.get_text(' ').replace(title, ' '))
        start = self.combine(day, clock)
        end = self.combine(day, end_clock) if clock and end_clock else None
        if (end or start) < datetime.now() and (clock or day < date.today()):
            return None

        url = self.normalize_url(link['href'], BASE)
        # The film program's pages differ by weekday but introduce the theater alike.
        detail = self._detail(url, key=title.split(':')[0] if is_film_program else url)
        if detail.get('members_only'):
            return None
        if is_film_program:
            # "Robert Flaherty Theater: Documentaries" says more than "...: Monday Film Program"
            title = detail.get('heading') or title
        image = card.select_one('img[src]')
        return self.make_event(
            title=title, start=start, end=end, url=url,
            description=detail.get('description', ''),
            image_url=self.normalize_url(image['src'], BASE) if image else '',
            category='Film' if is_film_program else '',
        )

    def _detail(self, url: str, key: str) -> dict:
        """Intro text of an event's own page; {} when it can't be read."""
        if key not in self._details:
            html = None if self._over_budget() else self.fetch_page(url, retry=1)
            main = self.parse_html(html).select_one('main') if html else None
            detail = {}
            if main:
                heading = main.select_one('.wysiwyg h2')
                paragraphs = [self.clean_text(p.get_text(' ')) for p in main.select('.wysiwyg p')]
                detail = {
                    'heading': self.clean_text(heading.get_text(' ')) if heading else '',
                    'description': next((p for p in paragraphs if len(p) > 40), '')[:1000],
                    'members_only': bool(re.search(r'\bMembership Level:|\bopen to [\w ]*members\b', main.get_text(' '), re.I)),
                }
            self._details[key] = detail
        return self._details[key]

    # -- exhibitions ------------------------------------------------------

    def _exhibitions(self) -> List[Event]:
        if datetime.now() - OPENED > timedelta(days=365):
            return []
        html = self.fetch_page(self.EXHIBITIONS_URL, retry=2)
        soup = self.parse_html(html) if html else None
        if not soup:
            return []
        # "<strong>Benton</strong> – selected works of ...<br/>"; other bold text has no dash.
        names = [self.clean_text(name.get_text(' ')) for name in soup.select('main .wysiwyg strong')
                 if re.match(r'\s*[–—-]\s*\S', str(name.next_sibling or ''))]
        names = [name for name in names if name and name != 'Cinema']  # Cinema is Star Wars in Motion
        if not names:
            return []
        shows = [
            ('Inaugural Exhibitions', self.EXHIBITIONS_URL, soup,
             f"The museum's opening exhibitions, across more than 30 galleries: {', '.join(names)}."),
            ('Star Wars in Motion', self.STAR_WARS_URL, None,
             'Vehicle designs, props, costumes and illustrations from the first six Star Wars films.'),
        ]
        events = []
        for title, url, page, description in shows:
            if page is None:
                html = self.fetch_page(url, retry=1)
                page = self.parse_html(html) if html else None
            cover = page.select_one('meta[property="og:image"]') if page else None
            event = self.make_event(
                title=title, start=OPENED, end=NO_CLOSING_DATE, url=url, description=description,
                image_url=cover['content'] if cover else '',
                category='Art',  # the site hides any other category after 90 days
            )
            if event:
                events.append(event)
        return events
