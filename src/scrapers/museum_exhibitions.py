"""
Current and upcoming exhibitions for the museum scrapers.

Most museum scrapers read an events calendar, which lists talks and tours but
not the shows on the walls. `@with_exhibitions(...)` on a scraper class adds
them: it reads the museum's exhibition pages (server HTML unless `js`) and
appends one event per show, from opening to closing day.

Dates follow what the museum prints (see `parse_run`):
  "Sep 20, 2026 - Jan 3, 2027"   the run
  "On view through May 30, 2027" today to that day: the opening isn't stated
  a run of over three years      today to the closing day, "On view since ..." in
                                 the description (longer runs display as permanent)
  "Dec 20, 2026-Fall 2027"       to the first day of that season, the last day
                                 it is sure to be open; the text goes in the description
  "Opening May 22, 2027"         the opening day alone
  "Ongoing"                      a permanent exhibit (Event.is_permanent)
A show with none of these is looked up on its own page, else skipped.
"""
import functools
import re
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable, List, NamedTuple, Optional, Tuple

from .museum_common import _MONTH_NUM, _MONTH_RE
from src.data.models import PERMANENT_AFTER, Event

TIME_BUDGET_SECONDS = 80
# Never shown as dates: the site labels these "On view / Permanent".
PERMANENT_RUN = (date(2020, 1, 1), date(2050, 1, 1))

_DAY = rf'({_MONTH_RE})[a-z]*\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?'
_DASH = r'\s*(?:[-–—➽]+|\bto\b)\s*'
_RUN_RE = re.compile(rf'\b{_DAY}{_DASH}(?:{_DAY}|(\d{{1,2}}),?\s+(\d{{4}}))', re.I)
_SEASON_RE = re.compile(rf'\b{_DAY}{_DASH}((spring|summer|fall|autumn|winter)\s+(\d{{4}}))', re.I)
_OPEN_ENDED_RE = re.compile(rf'\b{_DAY}{_DASH}ongoing\b', re.I)
_THROUGH_RE = re.compile(rf'\bthrough\s+{_DAY}', re.I)
_OPENS_RE = re.compile(rf'\bopen(?:s|ing)\s+{_DAY}', re.I)
_ONGOING_RE = re.compile(r'\bongoing\b|\bpermanent(?:ly)?\b|\balways on view\b', re.I)
_SEASON_MONTH = {'spring': 3, 'summer': 6, 'fall': 9, 'autumn': 9, 'winter': 12}


class Run(NamedTuple):
    start: date
    end: Optional[date]
    note: str = ''


def _day(month: str, day: str, year) -> date:
    return date(int(year), _MONTH_NUM[month[:3].lower()], int(day))


def parse_run(text: str, today: Optional[date] = None) -> Optional[Run]:
    """The dates a show runs, or None when `text` doesn't state them in full."""
    text = re.sub(r'\s+', ' ', text or '')
    today = today or date.today()
    try:
        m = _RUN_RE.search(text)
        if m:
            m1, d1, y1, m2, d2, y2, same_month_day, same_month_year = m.groups()
            if same_month_day:
                m2, d2, y2 = m1, same_month_day, same_month_year
            if not y2:
                return None
            end = _day(m2, d2, y2)
            start = _day(m1, d1, y1 or y2)
            if not y1 and start > end:
                start = _day(m1, d1, int(y2) - 1)
            if end - start > PERMANENT_AFTER and end >= today:
                # It has a closing day, so it must not be labelled permanent.
                return Run(today, end, f'On view since {start:%B %-d, %Y}.')
            return Run(start, end) if start <= end else None
        m = _SEASON_RE.search(text)
        if m and m.group(3):
            end = date(int(m.group(6)), _SEASON_MONTH[m.group(5).lower()], 1)
            start = _day(m.group(1), m.group(2), m.group(3))
            return Run(start, end, f'On view through {m.group(4)}.') if start <= end else None
        if _OPEN_ENDED_RE.search(text):
            return Run(*PERMANENT_RUN)
        m = _THROUGH_RE.search(text)
        if m and m.group(3):
            end = _day(*m.groups())
            return Run(min(today, end), end)
        m = _OPENS_RE.search(text)
        if m and m.group(3):
            return Run(_day(*m.groups()), None)
    except ValueError:
        return None
    return Run(*PERMANENT_RUN) if _ONGOING_RE.search(text) else None


@dataclass(frozen=True)
class Exhibitions:
    """Where a museum lists its shows, and the CSS selectors to read a card."""
    urls: Tuple[str, ...]
    card: str
    title: str
    venue: Tuple[str, str, float, float]  # name, address, lat, lng
    date: str = ''               # '' reads the whole card
    description: str = ''
    link: str = 'a[href]'        # unless the card itself is the link
    free: bool = False           # admission is free for every show
    js: bool = False             # the listing is filled in by the browser
    detail: str = ''             # part of the show's own page that states its dates
    keep: Optional[Callable[[str], bool]] = None  # given the card's text
    max_details: int = 12


def collect_exhibitions(scraper, cfg: Exhibitions, started: Optional[float] = None) -> List[Event]:
    """`started`: when the scrape began (time.monotonic()). The runner kills a
    scraper at 120 s and discards everything, so no request starts late."""
    started = time.monotonic() if started is None else started
    over_budget = getattr(scraper, '_over_budget', lambda: False)

    def out_of_time():
        return over_budget() or time.monotonic() - started > TIME_BUDGET_SECONDS

    events, seen, shown, details = [], set(), set(), 0
    for listing in cfg.urls:
        if out_of_time():
            scraper.log("  - out of time, skipping the remaining exhibitions")
            break
        html = scraper.fetch_page_js(listing, wait_selector=cfg.card) if cfg.js else scraper.fetch_page(listing, retry=2)
        cards = scraper.parse_html(html).select(cfg.card) if html else []
        if not cards:
            scraper.log(f"  - no exhibitions found at {listing}")
        for card in cards:
            def text(selector):
                node = card.select_one(selector) if selector else None
                return scraper.clean_text(node.get_text(' ')) if node else ''

            for br in card.select(f'{cfg.title} br'):
                br.replace_with(': ')  # artist, then the show's name
            title = re.sub(r'\s+:', ':', text(cfg.title))
            link = card if card.name == 'a' else card.select_one(cfg.link)
            url = scraper.normalize_url(link['href'], listing) if link and link.get('href') else ''
            whole = scraper.clean_text(card.get_text(' '))
            if not title or not url or url in seen or (cfg.keep and not cfg.keep(whole)):
                continue
            seen.add(url)

            when = text(cfg.date) if cfg.date else whole.replace(title, ' ')
            run = parse_run(when)
            if (not run or (run.end is None and cfg.detail)) and cfg.detail and details < cfg.max_details and not out_of_time():
                details += 1
                page = scraper.fetch_page(url, retry=1)
                block = scraper.parse_html(page).select_one(cfg.detail) if page else None
                run = (parse_run(block.get_text(' ')) if block else None) or run
            if not run:
                scraper.log(f"  - no closing date stated, skipping exhibition: {title} ({when[:60]})")
                continue
            if (run.end or run.start) < datetime.now().date():
                continue

            if (title.lower(), run.end) in shown:
                continue  # one show listed under two addresses
            shown.add((title.lower(), run.end))

            name, address, lat, lng = cfg.venue
            event = scraper.create_event(
                title=title,
                description=' '.join(p for p in (run.note, text(cfg.description)) if p)[:1000],
                venue_name=name, address=address, latitude=lat, longitude=lng,
                event_date=datetime(run.start.year, run.start.month, run.start.day),
                end_date=datetime(run.end.year, run.end.month, run.end.day) if run.end else None,
                url=url, image_url=_image(scraper, card, listing),
                category='Art',  # the site hides any other category after 90 days
                is_free=cfg.free, price_note='Free admission' if cfg.free else '',
            )
            if event:
                events.append(event)
    scraper.log(f"Found {len(events)} exhibition(s)")
    return events


def _image(scraper, card, base: str) -> str:
    for img in card.select('noscript img, img'):
        src = img.get('data-src') or img.get('src') or ''
        if src and not src.startswith(('data:', '//:0')):
            return scraper.normalize_url(src, base)
    return ''


def with_exhibitions(cfg: Exhibitions):
    """Class decorator: scrape() also returns the museum's exhibitions. A failure
    on either side leaves the other's events in place."""
    def decorate(cls):
        scrape = cls.scrape

        @functools.wraps(scrape)
        def scrape_with_exhibitions(self):
            started = time.monotonic()
            events = list(scrape(self) or [])
            try:
                events += collect_exhibitions(self, cfg, started)
            except Exception as e:
                self.log(f"  x exhibitions failed: {e}")
            return events
        cls.scrape = scrape_with_exhibitions
        cls.EXHIBITIONS = cfg
        return cls
    return decorate
