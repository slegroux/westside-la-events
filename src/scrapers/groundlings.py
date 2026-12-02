"""
Scraper for The Groundlings Theatre (7307 Melrose Ave).
Source: https://www.groundlings.com/shows

Only the public shows page is read. Dated ticketing (purchase.groundlings.com)
sits behind Imperva and is never requested; the "Find Tickets" links are not
followed. The page gives three kinds of schedule text:

* "Now Playing" shows with a weekly schedule in words ("Fridays & Saturdays @
  7:30pm & 9:30pm", optionally "Opens Dec 4th | ..."). Performances are listed
  only from that stated schedule, for at most WEEKS_AHEAD weeks.
* "Now Playing" one-offs ("December 26th @ 7:30pm", "Doors open @ 9pm | Show @
  10pm"), listed as dated.
* "Other Upcoming Shows": one or more "Dec 3 @ 7:30 pm" lines, listed as dated.

A show whose text states neither a weekly schedule nor a date yields nothing,
and its title is logged. Each performance gets a fragment URL
(``/shows/<slug>#<iso-minute>``) so repeats of one show stay distinct.
"""
import re
from datetime import date, datetime, timedelta
from typing import List

from .comedy_clubs import (
    ComedyClubScraper, MONTHS, WEEKDAYS, CLOCK_RE, month_number, parse_clock, resolve_date,
)
from src.data.models import Event

_MONTH = (
    r'(?:January|February|March|April|May|June|July|August|September|October|'
    r'November|December|' + '|'.join(m.capitalize() for m in MONTHS) + r')'
)
# "Dec 4th", "December 26th"
_MONTH_DAY_RE = re.compile(rf'\b({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b', re.I)
# "Dec 3 @ 7:30 pm"
_DATED_SHOW_RE = re.compile(
    rf'\b({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*@\s*(\d{{1,2}}(?::\d{{2}})?\s*[ap]m)', re.I)
_OPENS_RE = re.compile(rf'\bOpens\s+({_MONTH})\.?\s+(\d{{1,2}})', re.I)
_WEEKDAY_RE = re.compile(r'\b(Mon|Tues?|Wed(?:nes)?|Thu(?:rs?)?|Fri|Sat(?:ur)?|Sun)(?:day)?s?\b', re.I)
_SHOW_TIME_RE = re.compile(r'Show\s*@\s*(\d{1,2}(?::\d{2})?\s*[ap]m)', re.I)


class GroundlingsScraper(ComedyClubScraper):
    """Scraper for The Groundlings shows page."""

    VENUE_NAME = 'The Groundlings Theatre'
    VENUE_ADDRESS = '7307 Melrose Ave, Los Angeles, CA 90046'
    VENUE_LAT = 34.0838
    VENUE_LNG = -118.3490

    BASE_URL = 'https://www.groundlings.com'
    LISTING_URL = 'https://www.groundlings.com/shows'
    WEEKS_AHEAD = 8

    def __init__(self):
        super().__init__('The Groundlings')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of The Groundlings...")
        html = self.fetch_page(self.LISTING_URL)
        if not html:
            self.log("Failed to fetch the Groundlings shows page")
            return []

        soup = self.parse_html(html)
        now = datetime.now()
        events: List[Event] = []
        seen = set()
        undated = []

        infos = soup.select('.show-info')
        self.log(f"Found {len(infos)} listed show(s)")
        for info in infos:
            link = info.select_one('.show-title a[href]')
            title = self.clean_text(link.get_text(' ', strip=True)) if link else ''
            if not title:
                continue
            date_p = info.select_one('p.date')
            # Now Playing shows keep their schedule in p.date; "Other Upcoming"
            # shows put their dated lines straight in the block.
            text = date_p.get_text(' ', strip=True) if date_p else info.get_text('\n', strip=True)
            starts = self.performances(text, now.date())
            if not starts:
                undated.append(title)
                continue
            desc_p = info.select_one('p.description')
            description = self.clean_text(desc_p.get_text(' ', strip=True)) if desc_p else ''
            if date_p and (_WEEKDAY_RE.search(text) or 'doors' in text.lower()):
                description = f"{description} Schedule: {self.clean_text(text)}".strip()
            page = self.normalize_url(link['href'], self.BASE_URL)
            for start in starts:
                url = f"{page}#{start:%Y-%m-%dT%H:%M}"
                if start < now or url in seen:
                    continue
                seen.add(url)
                event = self.make_show(title=title, start=start, url=url, description=description)
                if event:
                    events.append(event)

        if undated:
            self.log(f"No stated dates or weekly schedule for {len(undated)} show(s): {', '.join(undated)}")
        self.log(f"Scraped {len(events)} upcoming performance(s)")
        return events

    def performances(self, text: str, today: date) -> List[datetime]:
        """Performance start times that `text` states in words.

        Dated lines win; otherwise a weekly schedule is expanded from the later
        of today and its "Opens" date, for WEEKS_AHEAD weeks.
        """
        dated = [(m.group(1), m.group(2), parse_clock(m.group(3))) for m in _DATED_SHOW_RE.finditer(text)]
        if not dated and not _OPENS_RE.search(text):
            # "December 31st: Doors open @ 9pm | Show @ 10pm" / "December 26th @ 7:30pm"
            one = _MONTH_DAY_RE.search(text)
            if one:
                shown = _SHOW_TIME_RE.search(text)
                dated = [(one.group(1), one.group(2), parse_clock(shown.group(1) if shown else text[one.end():]))]
        out: List[datetime] = []
        for month_name, day, clock in dated:
            d = resolve_date(month_number(month_name), int(day), today=today)
            if d and clock:
                out.append(datetime.combine(d, clock))
        return sorted(out) if out else self._weekly(text, today)

    def _weekly(self, text: str, today: date) -> List[datetime]:
        days = {WEEKDAYS[m.group(1)[:3].lower()] for m in _WEEKDAY_RE.finditer(text)}
        if '@' not in text or not days:
            return []
        clocks = sorted({
            c for c in (parse_clock(m.group(0)) for m in CLOCK_RE.finditer(text.split('@', 1)[1])) if c
        })
        if not clocks:
            return []
        start = today
        opens = _OPENS_RE.search(text)
        if opens:
            opened = resolve_date(month_number(opens.group(1)), int(opens.group(2)), today=today)
            if not opened:
                return []
            start = max(today, opened)
        return [
            datetime.combine(start + timedelta(days=i), c)
            for i in range(self.WEEKS_AHEAD * 7)
            if (start + timedelta(days=i)).weekday() in days
            for c in clocks
        ]
