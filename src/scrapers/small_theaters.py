"""
Scrapers for small Westside stages whose sites publish a run as plain text.

Odyssey Theatre, The Actors' Gang, Kentwood Players, Theatre 40, Pacific
Resident Theatre and Theatre Palisades each lay their pages out differently,
but all of them state a run's dates and showtimes in prose. The text parsing
and the run-to-events rule live in theater_runs.py; each class here only knows
where its venue keeps that text.
"""
import re
import time
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from .base import DeadlineSession
from .theater_runs import (
    MAX_WEEKS, TheaterScraper, clock, fix_caps, now_la, parse_clock,
    parse_dark_dates, parse_dated_performances, parse_date_range,
    parse_weekly_schedule, resolve_date, month_number, _TIME_RE, _MONTH, _WEEKDAY, _WEEKDAYS,
)
from src.data.models import Event

_PRICE_RE = re.compile(r'\bTickets?:?\s*\$\s?(\d+(?:\.\d{2})?)', re.I)
_FREE_RE = re.compile(r'\bfree (?:reservation|admission|event)\b', re.I)
_FAMILY_RE = re.compile(r'\bfamily\s+(?:tradition|friendly|show)\b|\bfor\s+(?:kids|children|families)\b', re.I)
_PWYC = r'(?:pay[- ]what[- ]you[- ]can|pwyc)'
# "Thursdays are always pay-what-you-can!" / "Thursdays & Fridays are PWYC"
_PWYC_DAYS_RE = re.compile(
    rf'\b({_WEEKDAY}(?:\s*(?:,|&|and)\s*{_WEEKDAY})*)\s+(?:are|is)\s+(?:always\s+)?{_PWYC}', re.I)
_PWYC_ALL_RE = re.compile(rf'\ball\s+(?:shows|performances)\s+(?:are|is)\s+(?:always\s+)?{_PWYC}', re.I)


def _text_lines(soup) -> List[str]:
    """The page's visible text, one cleaned non-empty line per element."""
    for tag in soup(['script', 'style', 'noscript']):
        tag.decompose()
    lines = (re.sub(r'\s+', ' ', raw.replace('​', '')).strip()
             for raw in soup.get_text('\n').split('\n'))
    return [line for line in lines if line]


def _price(text: str) -> Optional[float]:
    m = _PRICE_RE.search(text)
    return float(m.group(1)) if m else None


class OdysseyTheatreScraper(TheaterScraper):
    """Odyssey Theatre Ensemble, West LA. /whats-on/ lists runs; each run's page
    carries its schedule under "Dates / Tickets / Special Events"."""

    VENUE_NAME = 'Odyssey Theatre'
    VENUE_ADDRESS = '2055 S Sepulveda Blvd, Los Angeles, CA 90025'
    VENUE_LAT = 34.0421743
    VENUE_LNG = -118.4397225
    MAX_RUNS = 8

    def __init__(self):
        super().__init__('Odyssey Theatre')
        self.base_url = 'https://odysseytheatre.com'

    def scrape(self) -> List[Event]:
        self.log("Starting scrape...")
        html = self.fetch_page(f'{self.base_url}/whats-on/')
        if not html:
            self.log("Failed to fetch the What's On page")
            return []
        today = now_la().date()
        events: List[Event] = []
        listed = self.parse_listing(html, today)
        self.log(f"{len(listed)} run(s) not yet over")
        for title, url, start, end in listed[:self.MAX_RUNS]:
            page = self.fetch_page(url)
            if not page:
                self.log(f"  - could not fetch {url}")
                continue
            events.extend(self.parse_run(title, url, start, end, page, today))
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def parse_listing(self, html: str, today: date) -> List[Tuple[str, str, date, date]]:
        soup = self.parse_html(html)
        runs = []
        for li in soup.select('li.show-listing__show'):
            title_el = li.select_one('.show-listing__title a')
            date_el = li.select_one('.show-listing__date')
            if not title_el or not date_el:
                continue
            rng = parse_date_range(self.clean_text(date_el.get_text(' ')), today)
            if not rng:
                self.log(f"  - no usable dates: {title_el.get_text(strip=True)}")
                continue
            if rng[1] < today:
                continue
            runs.append((self.clean_text(title_el.get_text(' ')),
                         self.normalize_url(title_el['href'], self.base_url), rng[0], rng[1]))
        return runs

    def parse_run(self, title: str, url: str, start: date, end: date, html: str,
                  today: date) -> List[Event]:
        lines = _text_lines(self.parse_html(html))
        try:
            i = next(n for n, l in enumerate(lines) if l.startswith('Dates / Tickets'))
        except StopIteration:
            self.log(f"  - no schedule section: {title}")
            return []
        j = next((n for n in range(i, len(lines)) if lines[n].startswith('Credits')), len(lines))
        section = '\n'.join(lines[i + 1:j])
        # Description: the paragraphs between the ticket button and the schedule.
        k = next((n for n in range(len(lines)) if lines[n] == 'Buy Tickets'), -1)
        description = self.clean_text(' '.join(lines[k + 1:i])[:500]) if k >= 0 else ''

        m = re.search(r'(?:begins|starts|curtain)[^\d\n]{0,15}(\d{1,2}(?::\d{2})?\s*[ap]\.?m)', section, re.I)
        return self.run_events(
            title, url, start, end, description=description,
            performances=parse_dated_performances(section, today, start, end),
            schedule=parse_weekly_schedule(section),
            dark=parse_dark_dates(section, start),
            single_time=parse_clock(m.group(1)) if m else None,
            price=_price(section),
        )


class ActorsGangScraper(TheaterScraper):
    """The Actors' Gang, Culver City. /events lists a run with its weekly schedule,
    plus the standing "Late Night Fridays"."""

    VENUE_NAME = "The Actors' Gang"
    VENUE_ADDRESS = '9070 Venice Blvd, Culver City, CA 90232'
    VENUE_LAT = 34.0264088
    VENUE_LNG = -118.3930267

    def __init__(self):
        super().__init__("The Actors' Gang")
        self.base_url = 'https://theactorsgang.com'

    def scrape(self) -> List[Event]:
        self.log("Starting scrape...")
        html = self.fetch_page(f'{self.base_url}/events')
        if not html:
            self.log("Failed to fetch the events page")
            return []
        events = self.parse_events(html, now_la().date())
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def parse_events(self, html: str, today: date) -> List[Event]:
        events: List[Event] = []
        for block in self.parse_html(html).select('.about-event'):
            img = block.select_one('img[alt]')
            link = block.select_one('a[href]')
            if not img or not link or not img['alt'].strip():
                continue
            title = fix_caps(self.clean_text(img['alt']))
            text = '\n'.join(_text_lines(block))
            schedule = parse_weekly_schedule(text)
            rng = parse_date_range(text, today)
            if not rng and schedule and re.search(r'\bevery\b', text, re.I):
                # A standing weekly series: list the next MAX_WEEKS weeks.
                rng = (today, today + timedelta(weeks=MAX_WEEKS))
            if not rng:
                self.log(f"  - no dates, skipping: {title}")
                continue
            body = [l for l in _text_lines(block) if l.upper() != title.upper()
                    and not l.startswith('GET TICKETS')]
            description = self.clean_text(' '.join(body)[:500])
            # Pay-what-you-can applies to the weekdays the block names, or to every
            # performance only when it says "all shows".
            note = 'Pay what you can'
            all_free = bool(_PWYC_ALL_RE.search(text))
            free_days = {_WEEKDAYS[w.lower()[:3]]
                         for m in _PWYC_DAYS_RE.finditer(text)
                         for w in re.findall(_WEEKDAY, m.group(1), re.I)}
            events.extend(self.run_events(
                title, link['href'], rng[0], rng[1], description=description,
                schedule=schedule, category='Family' if _FAMILY_RE.search(text) else '',
                price_note=note if all_free else '',
                price_note_by_weekday={d: note for d in free_days} or None,
            ))
        return events


class KentwoodPlayersScraper(TheaterScraper):
    """Kentwood Players at the Westchester Playhouse. The current show states
    its weekly schedule (and dark weekends); future shows give run dates only."""

    VENUE_NAME = 'Westchester Playhouse'
    VENUE_ADDRESS = '8301 Hindry Ave, Los Angeles, CA 90045'
    # Approximate: two blocks west of the 405 and two north of Manchester.
    VENUE_LAT = 33.9635
    VENUE_LNG = -118.4055

    def __init__(self):
        super().__init__('Kentwood Players')
        self.base_url = 'https://kentwoodplayers.org'

    def scrape(self) -> List[Event]:
        self.log("Starting scrape...")
        today = now_la().date()
        events: List[Event] = []
        current = self.fetch_page(f'{self.base_url}/current.aspx')
        if current:
            events.extend(self.parse_current(current, today))
        upcoming = self.fetch_page(f'{self.base_url}/upcoming_productions.aspx')
        if upcoming:
            events.extend(self.parse_upcoming(upcoming, today))
        if not current and not upcoming:
            self.log("Failed to fetch the show pages")
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def parse_current(self, html: str, today: date) -> List[Event]:
        lines = _text_lines(self.parse_html(html))
        try:
            i = next(n for n, l in enumerate(lines) if l.startswith('Kentwood Players presents'))
        except StopIteration:
            self.log("  - no current show")
            return []
        title = lines[i + 1]
        rest = '\n'.join(lines[i + 2:i + 25])
        rng = parse_date_range(rest, today)
        if not rng:
            self.log(f"  - no run dates: {title}")
            return []
        credits = [l for l in lines[i + 2:i + 6] if re.match(r'(Book|Music|Lyrics|by) ', l)]
        return self.run_events(
            title, f'{self.base_url}/current.aspx', rng[0], rng[1],
            description=self.clean_text(f"Kentwood Players present {title}. " + ' '.join(credits)),
            schedule=parse_weekly_schedule(rest),
            dark=parse_dark_dates(rest, rng[0]),
        )

    def parse_upcoming(self, html: str, today: date) -> List[Event]:
        lines = _text_lines(self.parse_html(html))
        events: List[Event] = []
        for n, line in enumerate(lines):
            rng = parse_date_range(line, today) if len(line) < 45 else None
            if not rng or n + 1 >= len(lines):
                continue
            title = lines[n + 1]
            credit = lines[n + 2] if n + 2 < len(lines) and lines[n + 2].lower().startswith(('by ', 'music by')) else ''
            events.extend(self.run_events(
                title, f'{self.base_url}/upcoming_productions.aspx', rng[0], rng[1],
                description=self.clean_text(f"Kentwood Players present {title}. {credit}"),
            ))
        return events


class Theatre40Scraper(TheaterScraper):
    """Theatre 40 in the Mary Levin Cutler Theatre at Beverly Hills High School.
    Each production page prints a performance calendar of dated shows."""

    VENUE_NAME = 'Theatre 40'
    VENUE_ADDRESS = '241 S Moreno Dr, Beverly Hills, CA 90212'
    VENUE_LAT = 34.0624211
    VENUE_LNG = -118.4111476
    MAX_RUNS = 8

    _MONTH_LINE = re.compile(
        r'^(JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER)$')

    def __init__(self):
        super().__init__('Theatre 40')
        self.base_url = 'https://theatre40.org'

    def scrape(self) -> List[Event]:
        self.log("Starting scrape...")
        html = self.fetch_page(f'{self.base_url}/productions/')
        if not html:
            self.log("Failed to fetch the productions page")
            return []
        urls = []
        for a in self.parse_html(html).find_all('a', href=True):
            href = self.normalize_url(a['href'], self.base_url)
            if re.search(r'/productions/[^/]+/?$', href) and href not in urls:
                urls.append(href)
        self.log(f"{len(urls)} production page(s)")
        today = now_la().date()
        events: List[Event] = []
        for url in urls[:self.MAX_RUNS]:
            page = self.fetch_page(url)
            if page:
                events.extend(self.parse_production(url, page, today))
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def parse_production(self, url: str, html: str, today: date) -> List[Event]:
        soup = self.parse_html(html)
        title_el = soup.find('h1') or soup.find('title')
        title = self.clean_text(title_el.get_text().split('|')[0]) if title_el else ''
        lines = _text_lines(soup)
        # The run's header states its year; finished runs keep a calendar with
        # no year, which would be misread as next year's, so those are skipped.
        rng = next((r for r in (parse_date_range(l, today) for l in lines[:80]
                                if re.search(r'\b20\d\d\b', l)) if r), None)
        try:
            cal = next(n for n, l in enumerate(lines) if l.upper() == 'PERFORMANCE CALENDAR')
        except StopIteration:
            cal = -1
        if not title or not rng or cal < 0:
            self.log(f"  - no title/dates/calendar: {url}")
            return []

        performances: List[datetime] = []
        price = None
        hm: Optional[Tuple[int, int]] = None
        month: Optional[int] = None
        for line in lines[cal + 1:cal + 40]:
            if line.upper().startswith('BOX OFFICE'):
                break
            t = _TIME_RE.fullmatch(line)
            if t:
                hm = clock(t)
            elif self._MONTH_LINE.match(line.upper()):
                month = month_number(line)
            elif month and hm and re.fullmatch(r'[\d,.\s]+', line):
                for day in re.findall(r'\d+', line):
                    d = resolve_date(month, int(day), None, today, rng[0], rng[1])
                    if d:
                        performances.append(datetime(d.year, d.month, d.day, *hm))
            elif re.fullmatch(r'\$\d+', line):
                price = float(line[1:])
        meta = soup.find('meta', attrs={'name': 'description'})
        description = self.clean_text(meta['content']) if meta and meta.get('content') else ''
        return self.run_events(title, url, rng[0], rng[1], description=description,
                               performances=sorted(performances), price=price)


class PacificResidentTheatreScraper(TheaterScraper):
    """Pacific Resident Theatre, Venice. Mainstage runs list dated showtimes on
    their own page; specials and concerts are cards on /now-playing/."""

    VENUE_NAME = 'Pacific Resident Theatre'
    VENUE_ADDRESS = '703 Venice Blvd, Venice, CA 90291'
    VENUE_LAT = 33.9909032
    VENUE_LNG = -118.4584826
    MAX_PAGES = 8
    # The runner kills a scraper at 120 s and discards what it has; stop
    # fetching well before that and keep what was read.
    SCRAPE_BUDGET_SECONDS = 80
    # Dated lines carry no year: accept a month/day only from this far back to
    # this far ahead of today, so a closed run's dates don't roll into next year.
    WINDOW_BACK_DAYS = 30
    WINDOW_AHEAD_DAYS = 120

    def __init__(self):
        super().__init__('Pacific Resident Theatre')
        self.base_url = 'https://pacificresidenttheatre.org'
        self._pages: Dict[str, Optional[str]] = {}
        self._deadline = float('inf')
        self.session = DeadlineSession(self.session, self)

    def _over_budget(self) -> bool:
        return time.monotonic() >= self._deadline

    def _get(self, url: str) -> Optional[str]:
        """fetch_page, once per URL (the site takes ~4 s a page), within the budget."""
        if url not in self._pages:
            if self._over_budget():
                return None
            self._pages[url] = self.fetch_page(url, retry=1)
        return self._pages[url]

    def _window(self, today: date) -> Tuple[date, date]:
        return (today - timedelta(days=self.WINDOW_BACK_DAYS),
                today + timedelta(days=self.WINDOW_AHEAD_DAYS))

    def scrape(self) -> List[Event]:
        self.log("Starting scrape...")
        self._deadline = time.monotonic() + self.SCRAPE_BUDGET_SECONDS
        home = self.fetch_page(self.base_url, retry=1)
        if not home:
            self.log("Failed to fetch the home page")
            return []
        today = now_la().date()
        events: List[Event] = []
        pages = self.nav_pages(home)
        self.log(f"{len(pages)} Now Playing page(s)")
        for url, nav_title in list(pages.items())[:self.MAX_PAGES]:
            if self._over_budget():
                self.log("  - time budget used up, skipping the remaining pages")
                break
            page = self._get(url)
            if page and 'Dates and Times' in page:
                events.extend(self.parse_mainstage(url, nav_title, page, today))
        now_playing = None if self._over_budget() else self._get(f'{self.base_url}/now-playing/')
        if now_playing:
            events.extend(self.parse_cards(now_playing, pages, today))
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def nav_pages(self, home_html: str) -> Dict[str, str]:
        """{url: link text} of the pages under the "Now Playing" menu."""
        soup = self.parse_html(home_html)
        for a in soup.find_all('a', href=re.compile(r'/now-playing/?$')):
            menu = a.find_next_sibling('ul')
            if menu:
                return {sub['href']: self.clean_text(sub.get_text(' '))
                        for sub in menu.find_all('a', href=True)}
        return {}

    def parse_mainstage(self, url: str, title: str, html: str, today: date) -> List[Event]:
        """One event per dated line under "Dates and Times"; a following
        "SOLD OUT" line marks that performance."""
        lines = _text_lines(self.parse_html(html))
        try:
            i = next(n for n, l in enumerate(lines) if l == 'Dates and Times')
        except StopIteration:
            return []
        events: List[Event] = []
        window = self._window(today)
        for n in range(i + 1, len(lines)):
            shows = parse_dated_performances(lines[n], today, *window)
            if not shows:
                if events and 'sold out' not in lines[n].lower():
                    break
                continue
            sold = n + 1 < len(lines) and 'sold out' in lines[n + 1].lower()
            events.extend(self.run_events(
                title, url, shows[0].date(), shows[0].date(), performances=shows,
                price_note='Sold out' if sold else '',
            ))
        return events

    def parse_cards(self, html: str, nav: Dict[str, str], today: date) -> List[Event]:
        soup = self.parse_html(html)
        events: List[Event] = []
        for book in soup.find_all('a', string=re.compile(r'Book Tickets', re.I)):
            card = book.find_parent(class_='vc_inner')
            if not card:
                continue
            window = self._window(today)
            strong = next((s for s in card.find_all('strong')
                           if parse_dated_performances(s.get_text(' '), today, *window)), None)
            if not strong:
                continue
            shows = parse_dated_performances(strong.get_text(' '), today, *window)
            more = card.find('a', string=re.compile(r'Learn More', re.I))
            title = self.card_title(more['href'] if more else '', nav, shows[0], card)
            if not title:
                self.log("  - card without a title, skipping")
                continue
            body = card.select_one('[data-testid="text-content"]')
            events.extend(self.run_events(
                title, book['href'], shows[0].date(), shows[-1].date(),
                description=self.clean_text(body.get_text(' ')) if body else '',
                performances=shows, price=_price(card.get_text(' ')),
            ))
        return events

    _GENERIC_TITLES = {'special event', 'special events', 'concert', 'concerts', 'event', 'events',
                       'about', 'now playing', 'tickets', 'book tickets', 'learn more'}
    _NOT_A_TITLE_RE = re.compile(
        rf'\$|\b(?:tickets?|book)\b|\b{_MONTH}\s*\d|\b\d{{3,5}}\s+\w+\s+(?:blvd|st|ave)\b', re.I)

    def _usable_title(self, text: str) -> bool:
        """A title, not a menu label, a date, a price or an address."""
        text = self.clean_text(text)
        return (bool(text) and len(text) <= 90
                and text.lower().strip(' :.-') not in self._GENERIC_TITLES
                and not _TIME_RE.search(text) and not self._NOT_A_TITLE_RE.search(text))

    def card_title(self, detail_url: str, nav: Dict[str, str], first: datetime,
                   card=None) -> str:
        """The strong line just above this date on the detail page (a page may hold
        several concerts), else a heading or strong line in the card itself, else
        the menu's name for the page. Generic labels ("Special Event", "Concerts")
        are never a title; with nothing better the card is skipped (empty string).
        """
        page = self._get(detail_url) if detail_url else None
        if page:
            strongs = [self.clean_text(s.get_text(' ')) for s in self.parse_html(page).find_all('strong')]
            for n, text in enumerate(strongs):
                found = parse_dated_performances(text, first.date())
                if n and found and found[0].date() == first.date() and self._usable_title(strongs[n - 1]):
                    return strongs[n - 1]
        if card is not None:
            for el in card.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'strong']):
                if self._usable_title(el.get_text(' ')):
                    return self.clean_text(el.get_text(' '))
        name = nav.get(detail_url, '')
        return name if self._usable_title(name) else ''


class TheatrePalisadesScraper(TheaterScraper):
    """Theatre Palisades, whose own stage was lost in the 2025 fire. Its home page
    announces shows at borrowed venues as "Dec 16 | Morgan-Wixson Theatre"."""

    # Only venues listed here are used: the home page gives a name, not an address.
    VENUES = {
        'morgan-wixson theatre': ('Morgan-Wixson Theatre',
                                  '2627 Pico Blvd, Santa Monica, CA 90405',
                                  34.0233889, -118.4622175),
    }
    _HEAD_RE = re.compile(rf'^([A-Za-z]{{3,9}})\.?\s+(\d{{1,2}})\s*\|\s*(.+)$')

    def __init__(self):
        super().__init__('Theatre Palisades')
        self.base_url = 'https://theatrepalisades.org'

    def scrape(self) -> List[Event]:
        self.log("Starting scrape...")
        html = self.fetch_page(self.base_url)
        if not html:
            self.log("Failed to fetch the home page")
            return []
        events = self.parse_home(html, now_la().date())
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def parse_home(self, html: str, today: date) -> List[Event]:
        soup = self.parse_html(html)
        events: List[Event] = []
        for p in soup.find_all('p'):
            strong = p.find('strong')
            em = p.find('em')
            m = self._HEAD_RE.match(self.clean_text(strong.get_text(' '))) if strong else None
            if not m or not em:
                continue
            try:
                day = resolve_date(month_number(m.group(1)), int(m.group(2)), None, today)
            except KeyError:
                continue
            title = self.clean_text(em.get_text(' '))
            venue = self.VENUES.get(m.group(3).strip().lower())
            if not day or not venue:
                self.log(f"  - skipping (date or venue not usable): {title} / {m.group(3)}")
                continue
            # The showtime and reservation link follow the announcement.
            tail = []
            for sib in p.find_all_next(limit=40):
                if sib.name == 'p' and sib is not p and self._HEAD_RE.match(self.clean_text(sib.get_text(' '))):
                    break
                tail.append(sib)
            tail_text = ' '.join(t.get_text(' ') for t in tail if t.name in ('div', 'a'))[:600]
            hm = parse_clock(tail_text)
            link = next((a['href'] for a in tail if a.name == 'a' and a.get('href') and 'show=' in a['href']), '')
            if not hm or not link:
                self.log(f"  - no showtime or ticket link: {title}")
                continue
            name, address, lat, lng = venue
            events.extend(self.run_events(
                title, link, day, day, single_time=hm,
                description=f"Theatre Palisades presents {title} at {name}.",
                is_free=bool(_FREE_RE.search(tail_text)),
                venue_name=name, address=address, latitude=lat, longitude=lng,
            ))
        return events
