"""
Scraper for The Crow (comedy venue at Bergamot Station, Santa Monica).
Source: https://www.crowcomedy.com/shows

The venue's Squarespace page embeds an eventscalendar.co widget that draws its
cards client-side inside a shadow root, so they are neither in the static HTML
nor in Playwright's page.content(). We render the venue's own public page in a
browser and read the cards out of that shadow root; the widget's API is never
called directly. The widget shows the next ~30 listings, each with a full date,
a start/end time and an Eventbrite link (unique per listing).
"""
import re
from collections import Counter
from datetime import date, datetime, timedelta
from typing import List, Optional, Tuple

from .base import BaseScraper
from src.data.models import Event


class TheCrowScraper(BaseScraper):
    """Scraper for The Crow comedy shows via the rendered eventscalendar.co widget."""

    BASE_URL = 'https://www.crowcomedy.com'
    EVENTS_URL = 'https://www.crowcomedy.com/shows'

    VENUE_NAME = 'The Crow (Bergamot Station F4)'
    VENUE_ADDRESS = '2525 Michigan Ave, Unit F4, Santa Monica, CA 90404'
    VENUE_LAT = 34.0283044
    VENUE_LNG = -118.4676682

    RENDER_TIMEOUT_MS = 30000

    # Returns the widget's shadow-root markup, or '' when it is absent.
    _SHADOW_JS = """() => {
        const el = document.querySelector('[data-events-calendar-app]');
        return el && el.shadowRoot ? el.shadowRoot.innerHTML : '';
    }"""
    _CARDS_READY_JS = """() => {
        const el = document.querySelector('[data-events-calendar-app]');
        return !!(el && el.shadowRoot && el.shadowRoot.querySelector('.cl-event-card'));
    }"""

    def __init__(self):
        super().__init__('The Crow')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape (rendered eventscalendar.co widget)...")
        html = self._render_widget()
        if not html:
            self.log("Widget did not render any events")
            return []

        soup = self.parse_html(html)
        cards = soup.select('.cl-event-card')
        self.log(f"Found {len(cards)} event card(s)")

        parsed = []
        for card in cards:
            try:
                item = self._parse_card(card)
            except Exception as e:
                self.log(f"  ✗ error parsing card: {e}")
                continue
            if item:
                parsed.append(item)

        # Eventbrite series can reuse one URL for several dates; the database
        # merges same-URL events within 24 h, so make those URLs unique.
        url_counts = Counter(item['url'] for item in parsed)

        now = datetime.now()
        events: List[Event] = []
        seen = set()
        for item in parsed:
            if (item['end'] or item['start']) < now:
                continue
            key = (item['title'].lower(), item['start'])
            if key in seen:
                continue
            seen.add(key)
            url = item['url']
            if url_counts[url] > 1:
                url = f"{url}#{item['start'].strftime('%Y-%m-%dT%H:%M')}"
            event = self.create_event(
                title=item['title'],
                description=item['description'],
                venue_name=self.VENUE_NAME,
                address=self.VENUE_ADDRESS,
                event_date=item['start'],
                end_date=item['end'],
                url=url,
                image_url=item['image'],
                category='Comedy',
                latitude=self.VENUE_LAT,
                longitude=self.VENUE_LNG,
            )
            if event:
                events.append(event)

        self.log(f"Scraped {len(events)} upcoming event(s)")
        return events

    def _render_widget(self) -> str:
        """Render the venue's page and return the widget's shadow-root HTML."""
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
                try:
                    page = browser.new_page(viewport={'width': 1400, 'height': 1000})
                    page.goto(self.EVENTS_URL, wait_until='domcontentloaded',
                              timeout=self.RENDER_TIMEOUT_MS)
                    page.wait_for_function(self._CARDS_READY_JS,
                                           timeout=self.RENDER_TIMEOUT_MS)
                    return page.evaluate(self._SHADOW_JS) or ''
                finally:
                    browser.close()
        except Exception as e:
            self.log(f"Error rendering {self.EVENTS_URL}: {e}")
            return ''

    def _parse_card(self, card) -> Optional[dict]:
        title_el = card.select_one('.cl-event-card__title')
        title = self.clean_text(title_el.get_text(' ')) if title_el else ''
        date_el = card.select_one('.cl-event__field--date .cl-event__field__value')
        date_text = self._plain(date_el.get_text(' ')) if date_el else ''
        if not title or not date_text:
            self.log(f"  - skipping undated card: {title or '(untitled)'}")
            return None

        first_day, last_day = self._parse_days(date_text)
        if not first_day:
            self.log(f"  - skipping '{title}': unrecognised date '{date_text}'")
            return None

        time_el = card.select_one('.cl-event__field--time .cl-event__field__value')
        start_t, end_t = self._parse_times(time_el.get_text(' ') if time_el else '')
        # No time listed -> midnight, which the UI treats as "no time".
        start = datetime.combine(first_day, start_t or datetime.min.time())

        # A multi-week run (class series) is listed at its first session, as
        # broad_stage does for a date range; a single show gets its end time.
        end = None
        if not last_day and start_t and end_t:
            end = datetime.combine(first_day, end_t)
            if end <= start:
                end += timedelta(days=1)

        desc_el = card.select_one('.cl-event-card__description__text')
        description = self.clean_text(desc_el.get_text(' ')) if desc_el else ''
        if last_day:
            run = f"Runs {date_text}."
            description = f"{description} {run}".strip()

        link = card.select_one('.cl-event-card__title a[href]')
        url = link['href'] if link else self.EVENTS_URL

        image = ''
        img_el = card.select_one('.cl-image__img')
        if img_el:
            m = re.search(r'url\(["\']?([^"\')]+)', img_el.get('style', ''))
            image = m.group(1) if m else ''

        return {'title': title, 'start': start, 'end': end, 'description': description,
                'url': url, 'image': image}

    @staticmethod
    def _plain(text: str) -> str:
        """Collapse whitespace, including the widget's zero-width spaces."""
        return re.sub(r'\s+', ' ', text.replace('​', ' ')).strip()

    @classmethod
    def _parse_days(cls, text: str) -> Tuple[Optional[date], Optional[date]]:
        """'Tuesday, December 1, 2026' or 'Mon, Jan 11 - Mon, Mar 15, 2027'.

        Returns (first_day, last_day); last_day is None for a single day.
        A start without a year takes the end's year (previous year when the
        start month is later), and a range without any year is rejected.
        """
        part = r'(?:[A-Za-z]+,\s*)?([A-Za-z]+)\.?\s+(\d{1,2})(?:,\s*(\d{4}))?'
        m = re.fullmatch(part + r'(?:\s*-\s*' + part + r')?', text)
        if not m:
            return None, None
        m1, d1, y1, m2, d2, y2 = m.groups()
        start_month = cls._month(m1)
        if not start_month:
            return None, None
        if not m2:
            return (date(int(y1), start_month, int(d1)), None) if y1 else (None, None)
        end_month = cls._month(m2)
        if not end_month or not y2:
            return None, None
        year1 = int(y1) if y1 else int(y2) - (1 if start_month > end_month else 0)
        return date(year1, start_month, int(d1)), date(int(y2), end_month, int(d2))

    @staticmethod
    def _month(name: str) -> Optional[int]:
        for fmt in ('%B', '%b'):
            try:
                return datetime.strptime(name, fmt).month
            except ValueError:
                continue
        return None

    @staticmethod
    def _parse_times(text: str):
        """'7:00pm - 8:30pm' -> (time(19, 0), time(20, 30)); missing parts are None."""
        times = []
        for h, mi, ap in re.findall(r'(\d{1,2})(?::(\d{2}))?\s*([ap])m', text, re.I):
            hour = int(h) % 12 + (12 if ap.lower() == 'p' else 0)
            times.append(datetime(2000, 1, 1, hour, int(mi or 0)).time())
        return (times[0] if times else None, times[1] if len(times) > 1 else None)
