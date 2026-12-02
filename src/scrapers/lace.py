"""
Scraper for LACE, Los Angeles Contemporary Exhibitions (Hollywood).
Source: https://welcometolace.org/events/

Beyond the Westside. /events/ is a WordPress category archive of posts. There
are no event fields: each post's excerpt is plain text with the title, then a
date line, then the venue and its street address, e.g.

    Construction of Memory
    Saturday, November 7, 2026, 2–5 PM
    Cinelounge Sunset
    6464 Sunset Blvd., Los Angeles, CA 90028

Most LACE events are held off-site, so the venue and address come from the
post (geocoded), and LACE's own space is used only when a post names none.
Dates take the forms "Month D, YYYY", "Month D–D, YYYY" and "Month D–Month D,
YYYY", with an optional time after the year ("7–10 PM", "at 6 PM"). A post
without a date is skipped. Only the newest archive pages are read.
"""
import re
from datetime import datetime
from typing import List, Optional

from .artlogic import _MONTH_RE, _MONTHS
from .base import BaseScraper
from .beyond_galleries import BeyondGalleryMixin, apply_clock
from .yearless import la_now
from src.data.models import Event

_DATE_LINE_RE = re.compile(
    rf'(?P<m1>{_MONTH_RE})\.?\s+(?P<d1>\d{{1,2}})'
    rf'(?:\s*[-–—]\s*(?:(?P<m2>{_MONTH_RE})\.?\s+)?(?P<d2>\d{{1,2}}))?'
    r',?\s+(?P<year>\d{4})\b(?P<rest>.*)',
    re.I,
)
_ADDRESS_RE = re.compile(r',\s*(?:CA|California),?\s*\d{5}\b')
# A street address in any state: "6464 Sunset Blvd., Los Angeles, CA" (no zip)
# or "159 Pioneer St, Brooklyn, NY 11231".
_STREET_LINE_RE = re.compile(r'^\d{1,6}\s+\S.*,\s*(?P<state>[A-Z]{2}|California)\b,?\s*(?:\d{5})?\s*$')


class LACEScraper(BeyondGalleryMixin, BaseScraper):
    """Scraper for LACE's events archive."""

    VENUE_NAME = 'LACE (Los Angeles Contemporary Exhibitions)'
    VENUE_ADDRESS = '6522 Hollywood Blvd, Los Angeles, CA 90028'
    VENUE_LAT = 34.1015079
    VENUE_LNG = -118.3317499

    BASE_URL = 'https://welcometolace.org'
    EVENTS_URL = f'{BASE_URL}/events/'

    # Newest posts first; an upcoming event is on the first page or two.
    MAX_PAGES = 2

    def __init__(self):
        super().__init__('LACE')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of LACE...")
        events: List[Event] = []
        seen = set()
        for page in range(1, self.MAX_PAGES + 1):
            url = self.EVENTS_URL if page == 1 else f'{self.EVENTS_URL}page/{page}/'
            html = self.fetch_page(url, retry=3 if page == 1 else 1)
            if not html:
                self.log(f"Failed to fetch {url}")
                break
            posts = self.parse_html(html).select('main article.entry')
            if not posts:
                break
            for post in posts:
                try:
                    event = self._parse_post(post)
                except Exception as e:
                    self.log(f"  x error parsing a post: {e}")
                    continue
                if event and event.url not in seen:
                    seen.add(event.url)
                    events.append(event)
        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _parse_post(self, post) -> Optional[Event]:
        link = post.select_one('.entry-title a[href]')
        title = self.clean_text(link.get_text(' ')) if link else ''
        body = post.select_one('.entry-content p')
        if not (title and body):
            return None
        for more in body.select('a.more-link'):
            more.decompose()
        lines = [self.clean_text(ln) for ln in body.get_text().split('\n')]
        lines = [ln for ln in lines if ln]

        idx, m = next(((i, d) for i, ln in enumerate(lines)
                       if (d := _DATE_LINE_RE.search(ln))), (None, None))
        if m is None:
            self.log(f"  - no date line, skipping: {title}")
            return None
        month1 = _MONTHS.get(m.group('m1')[:3].lower())
        month2 = _MONTHS.get((m.group('m2') or m.group('m1'))[:3].lower())
        year = int(m.group('year'))
        try:
            end_day = datetime(year, month2, int(m.group('d2') or m.group('d1')))
            start_year = year - 1 if month1 > month2 else year  # "December 30 - January 2, 2027"
            start = datetime(start_year, month1, int(m.group('d1')))
        except (ValueError, TypeError):
            self.log(f"  - unreadable date {lines[idx]!r}, skipping: {title}")
            return None

        end = None
        if m.group('d2'):
            end = end_day if end_day > start else None
            timed = False
        else:
            start, end, timed = apply_clock(start, m.group('rest'))
        now = la_now()
        if (end or start) < (now if timed else datetime.combine(now.date(), datetime.min.time())):
            return None

        # Lines after the date: venue name(s), then the street address, then prose.
        after = lines[idx + 1:]
        addr_at = next((i for i, ln in enumerate(after)
                        if _ADDRESS_RE.search(ln) or _STREET_LINE_RE.match(ln)), None)
        if addr_at is not None:
            street = _STREET_LINE_RE.match(after[addr_at])
            if street and street.group('state') not in ('CA', 'California'):
                self.log(f"  - skipping '{title}': out of state ({after[addr_at]})")
                return None
            venue_lines, address = after[:addr_at], after[addr_at]
            prose = after[addr_at + 1:]
        else:
            venue_lines, address, prose = [], '', after

        kwargs = {}
        if address:
            kwargs.update(venue_name=', '.join(venue_lines) or address, address=address, latitude=None, longitude=None)
        image = post.select_one('img.entry-image')
        return self.gallery_event(
            title=title,
            description=' '.join(prose).rstrip(' .…') or title,
            event_date=start,
            end_date=end,
            url=self.normalize_url(link['href'], self.BASE_URL),
            image_url=image['src'] if image and image.get('src') else '',
            **kwargs,
        )
