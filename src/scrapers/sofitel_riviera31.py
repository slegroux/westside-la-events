"""
Scraper for Monday Jazz Night at Riviera 31, Sofitel Los Angeles at Beverly Hills.
Source: https://www.sofitel-los-angeles.com/dining-lounge/happenings/

The happenings page is hand-authored copy, not a dated listing. The jazz night
is described as standing programming: "Every Monday ... Show start at 8:30pm.
No Cover." Occurrences for the next 8 weeks are generated only while the page
still states a Monday recurrence and a start time; if the sentence goes away
the scraper returns nothing rather than keep projecting a show the hotel may
have dropped. Events are free only while "No Cover" is still stated.
"""
import re
from typing import List

from .base import BaseScraper
from .weekly import weekly_occurrences, parse_clock, WEEKDAYS
from src.data.models import Event


class SofitelRiviera31Scraper(BaseScraper):
    """Weekly Monday jazz night at Riviera 31 (Sofitel Los Angeles)."""

    VENUE_NAME = 'Riviera 31 at Sofitel Los Angeles'
    VENUE_ADDRESS = '8555 Beverly Blvd, Los Angeles, CA 90048'
    VENUE_LAT = 34.076334
    VENUE_LNG = -118.3787272

    WEEKS = 8

    # "Every Monday ... Show start at 8:30pm. No Cover". The window may not cross
    # another weekday's "Every Friday ..." copy, or that block would lend its
    # time (a Monday block with no time would read the Friday 10pm).
    _OTHER_DAY = r'(?:Tues|Wednes|Thurs|Fri|Satur|Sun)day'
    _RULE_RE = re.compile(
        rf'Every\s+Monday\b(?:(?!Every\s+{_OTHER_DAY}\b).){{0,800}}?Show\s+starts?\s+at\s+'
        r'(?P<time>\d{1,2}(?::\d{2})?\s*[ap]\.?m\.?)(?P<tail>.{0,40})',
        re.I,
    )
    # "Cello Maestro Ryan Cross and his band": the act, only if the Monday block
    # names one in its own words (the start of the sentence up to "and his band").
    _ACT_RE = re.compile(r'(?:^|[.!?]\s+)([^.!?]{3,60}?\s+and\s+(?:his|her|their)\s+band)\b')

    def __init__(self):
        super().__init__('Sofitel Riviera 31')
        self.base_url = 'https://www.sofitel-los-angeles.com'
        self.events_url = f'{self.base_url}/dining-lounge/happenings/'

    def scrape(self) -> List[Event]:
        self.log('Starting scrape...')
        try:
            html = self.fetch_page(self.events_url)
            if not html:
                self.log('Failed to fetch happenings page')
                return []

            text = ' '.join(self.parse_html(html).get_text(' ', strip=True).split())
            rule = self._RULE_RE.search(text)
            clock = parse_clock(rule.group('time')) if rule else None
            if not clock:
                self.log('Page no longer states "Every Monday ... Show start at"; no events')
                return []
            free = bool(re.search(r'no\s+cover', rule.group('tail'), re.I))
            act = self._ACT_RE.search(rule.group(0))
            who = f' with {act.group(1)}' if act else ''

            events = []
            for moment in weekly_occurrences([WEEKDAYS['monday']], clock, self.WEEKS):
                event = self.create_event(
                    title='Jazz Night at Riviera 31',
                    description=(f'Live jazz and blues every Monday{who} at Riviera 31, '
                                 'Sofitel Los Angeles. Seating is by bottle service. 21+.'),
                    venue_name=self.VENUE_NAME,
                    address=self.VENUE_ADDRESS,
                    event_date=moment,
                    url=f"{self.events_url}#{moment:%Y-%m-%d}",
                    category='Music',
                    is_free=free,
                    latitude=self.VENUE_LAT,
                    longitude=self.VENUE_LNG,
                )
                if event:
                    events.append(event)
            self.log(f'Generated {len(events)} Monday jazz nights')
            return events
        except Exception as e:
            self.log(f'Error during scrape: {e}')
            return []
