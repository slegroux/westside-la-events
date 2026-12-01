"""
Scraper for The Jazz Salon (Sunday night jazz at Vitello's, Studio City).
Source: https://jazzsalon.org/

This is a "beyond the Westside" source: 4349 Tujunga Ave is outside the
coverage box, so REGION opts it into the separate tab and its events are
validated against LA County instead.

The lineup is hand-typed WordPress block content. Each Sunday is a run of
blocks closed by a horizontal rule:

    <h3>SUNDAY, December 6, 2026 6:30 – 9:00 PM</h3>     # date + time range
    <figure><img ...></figure>                           # artist photo
    <h3>Living Legend Songwriter/Pianist/Singer, Betty Bryant!</h3>
    <p>Betty will be backed by sax great, Rob Kyle ...</p>
    <hr>

The date heading is sometimes split across two blocks ("SUNDAY, January 17,
2027" then "6:30 – 9:00 PM"). The year is printed, so nothing is inferred; the
printed weekday must match the date or the entry is skipped. Entries without a
stated time range are skipped (not guessed), and "dark tonight" / "buyout"
Sundays are not events. Each occurrence gets a ``#YYYY-MM-DD`` URL fragment
since every show shares the one page.
"""
import re
from datetime import datetime
from typing import List, Optional, Tuple

from .base import BaseScraper
from .weekly import la_now
from src.data.models import Event


MONTHS = {
    'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6,
    'july': 7, 'august': 8, 'september': 9, 'october': 10, 'november': 11, 'december': 12,
}


class JazzSalonScraper(BaseScraper):
    """Scraper for The Jazz Salon's Sunday lineup page."""

    REGION = 'beyond'

    LISTING_URL = 'https://jazzsalon.org/'

    VENUE_NAME = "Vitello's"
    VENUE_ADDRESS = '4349 Tujunga Ave, Studio City, CA 91604'
    VENUE_LAT = 34.1488688
    VENUE_LNG = -118.3791946

    # "SUNDAY, December 6, 2026" -- the weekday is checked against the date.
    _DATE_RE = re.compile(
        r'\b(MONDAY|TUESDAY|WEDNESDAY|THURSDAY|FRIDAY|SATURDAY|SUNDAY),?\s+'
        r'(January|February|March|April|May|June|July|August|September|October|November|December)'
        r'\s+(\d{1,2}),?\s+(\d{4})',
        re.I,
    )
    # "6:30 – 9:00 PM", "6:30 PM – 9 PM"
    _RANGE_RE = re.compile(
        r'(\d{1,2})(?::(\d{2}))?\s*([AP]M)?\s*[–—-]\s*(\d{1,2})(?::(\d{2}))?\s*([AP]M)',
        re.I,
    )
    _MINIMUM_RE = re.compile(r'\$\d+\s*/\s*person minimum[^.]*', re.I)
    # Only phrases that say the room is closed: a bare "dark" would drop a real
    # show such as "Dark Eyes" or "a dark-toned sax".
    _DARK_RE = re.compile(
        r'\bdark\s+(?:tonight|this\s+\w+|on\s+\w+)\b|\b(?:will\s+be|is|are)\s+dark\b|\bbuyout\b',
        re.I)

    # A first line this short is just a label for the next line ("Val Monroe!").
    _SHORT_LINE = 30

    def __init__(self):
        super().__init__("The Jazz Salon")

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of The Jazz Salon...")
        events: List[Event] = []

        html = self.fetch_page(self.LISTING_URL)
        if not html:
            self.log("Failed to fetch The Jazz Salon page")
            return events

        soup = self.parse_html(html)
        entries = self._entries(soup)
        self.log(f"Found {len(entries)} dated entr(y/ies)")
        if not entries:
            self.log("No dated Sunday entries on the page; returning no events")
            return events

        note = self._minimum_note(soup)
        now = la_now()
        seen = set()
        for header, lines, image in entries:
            try:
                event = self._build(header, lines, image, note, now)
            except Exception as e:
                self.log(f"  ✗ error parsing '{header}': {e}")
                continue
            if not event or event.url in seen:
                continue
            seen.add(event.url)
            events.append(event)
            self.log(f"  ✓ {event.event_date:%Y-%m-%d %H:%M} {event.title}")

        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _entries(self, soup) -> List[Tuple[str, List[str], str]]:
        """Group the flat block sequence into (date header, body lines, image).

        A date heading opens an entry; the next ``<hr>`` (or ``<h2>``) closes it.
        """
        entries: list = []
        current: Optional[list] = None
        for el in soup.find_all(['h2', 'h3', 'p', 'hr', 'figure']):
            if el.name in ('hr', 'h2'):
                current = None
                continue
            if el.name == 'figure':
                if current is not None and not current[2]:
                    img = el.find('img')
                    if img and img.get('src'):
                        current[2] = img['src'].strip()
                continue
            text = self.clean_text(el.get_text(' ', strip=True))
            if not text:
                continue
            if self._DATE_RE.search(text):
                current = [text, [], '']
                entries.append(current)
            elif current is not None:
                current[1].append(text)
        return entries

    def _build(self, header: str, lines: List[str], image: str, note: str,
               now: datetime) -> Optional[Event]:
        m = self._DATE_RE.search(header)
        month = MONTHS[m.group(2).lower()]
        day, year = int(m.group(3)), int(m.group(4))
        try:
            day_date = datetime(year, month, day)
        except ValueError:
            self.log(f"  ! skipping {m.group(0)!r}: not a real date")
            return None
        if day_date.strftime('%A').upper() != m.group(1).upper():
            self.log(f"  ! skipping {m.group(0)!r}: weekday does not match the date")
            return None

        # The time range is on the date line, or alone in the next block.
        lines = list(lines)
        time_m = self._RANGE_RE.search(header[m.end():])
        if not time_m and lines and self._RANGE_RE.fullmatch(lines[0].strip()):
            time_m = self._RANGE_RE.fullmatch(lines.pop(0).strip())
        if not time_m:
            self.log(f"  ! skipping {m.group(0)!r}: no stated time range")
            return None

        body = ' '.join(lines)
        if not lines or self._DARK_RE.search(body):
            self.log(f"  - {day_date:%Y-%m-%d}: no show ({body[:60]!r})")
            return None

        start, end = self._times(day_date, time_m)
        if start < now:
            return None

        title = self._title(lines)
        description = ' '.join(lines)
        description = f"{description} Sunday night jazz at the Velvet Martini Lounge at Vitello's."
        if note:
            description = f"{description} {note}"
        return self.create_event(
            title=f"Jazz Salon: {title}",
            description=description,
            venue_name=self.VENUE_NAME,
            address=self.VENUE_ADDRESS,
            event_date=start,
            end_date=end,
            url=f"{self.LISTING_URL}#{start:%Y-%m-%d}",
            image_url=image,
            category='Music',
            latitude=self.VENUE_LAT,
            longitude=self.VENUE_LNG,
        )

    @staticmethod
    def _times(day_date: datetime, m) -> Tuple[datetime, datetime]:
        """Build start/end from a range whose start may omit its AM/PM."""
        def to_24(hour, minute, meridiem):
            return hour % 12 + (12 if meridiem == 'PM' else 0), minute

        end_mer = m.group(6).upper()
        end_h, end_m = int(m.group(4)), int(m.group(5) or 0)
        start_h, start_m = int(m.group(1)), int(m.group(2) or 0)
        if m.group(3):
            start_mer = m.group(3).upper()
        elif start_h % 12 > end_h % 12:
            # "11 - 1 PM": the start is in the other half of the day.
            start_mer = 'AM' if end_mer == 'PM' else 'PM'
        else:
            start_mer = end_mer
        sh, sm = to_24(start_h, start_m, start_mer)
        eh, em = to_24(end_h, end_m, end_mer)
        start = day_date.replace(hour=sh, minute=sm)
        end = day_date.replace(hour=eh, minute=em)
        if end <= start:
            return start, None
        return start, end

    def _title(self, lines: List[str]) -> str:
        """First line, plus the second when that one is only a short name."""
        first = lines[0].rstrip(' !')
        if (
            len(lines) > 1
            and len(lines[1]) <= self._SHORT_LINE
            and not lines[1].lower().startswith('with ')
        ):
            first = f"{first} - {lines[1].rstrip(' !')}"
        return first if len(first) <= 120 else first[:117].rstrip() + '...'

    def _minimum_note(self, soup) -> str:
        """The venue's stated food/beverage minimum, if the page still says one."""
        m = self._MINIMUM_RE.search(soup.get_text(' ', strip=True))
        if not m:
            return ''
        return f"Vitello's charges a {m.group(0).strip().rstrip('.')}."
