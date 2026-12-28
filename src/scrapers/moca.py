"""
Scraper for MOCA (Museum of Contemporary Art, downtown LA).
Source: https://www.moca.org/events

The events page is a Next.js app that server-renders every upcoming event as a
card: date (one day, or a range such as "Dec 11—12, 2026"), an optional clock
time, the venue (MOCA Grand Avenue or The Geffen Contemporary), the title and a
type label. Cards tagged "Member Only" are dropped.

MOCA is downtown, outside the Westside box, so REGION puts it in the beyond tab.
"""
from typing import List

from .museum_common import MuseumScraper, parse_dates, parse_times
from .museum_exhibitions import Exhibitions, with_exhibitions
from src.data.models import Event


@with_exhibitions(Exhibitions(
    urls=('https://www.moca.org/exhibitions',),
    card='a[href^="/exhibitions/"][class*="_root"]', title='[class*="_title"] p',
    venue=('MOCA Grand Avenue', '250 S Grand Ave, Los Angeles, CA 90012', 34.0533, -118.2506),
))
class MOCAScraper(MuseumScraper):
    """Scraper for MOCA events."""

    REGION = 'beyond'

    BASE_URL = 'https://www.moca.org'
    EVENTS_URL = 'https://www.moca.org/events'

    # (name, street address, lat, lng): both checked against the address.
    GRAND = ('MOCA Grand Avenue', '250 S Grand Ave, Los Angeles, CA 90012', 34.0533, -118.2506)
    GEFFEN = ('The Geffen Contemporary at MOCA', '152 N Central Ave, Los Angeles, CA 90012', 34.0498, -118.2389)

    def __init__(self):
        super().__init__('MOCA')

    def scrape(self) -> List[Event]:
        self.log("Starting MOCA scrape...")
        self._start_budget()
        html = self.fetch_page(self.EVENTS_URL, retry=2)
        if not html:
            self.log("Failed to fetch the MOCA events page")
            return []

        cards = self.parse_html(html).select('a.cM_neq_root')
        events: List[Event] = []
        dropped = {'member': 0, 'past': 0, 'undated': 0}
        seen = set()
        for card in cards:
            event = self._parse_card(card, dropped)
            if event and event.url not in seen:
                seen.add(event.url)
                events.append(event)

        self.log(f"{len(cards)} card(s): kept {len(events)}, dropped {dropped}")
        return events

    def _parse_card(self, card, dropped: dict):
        if card.select_one('.cM_neq_tag') and 'member' in card.select_one('.cM_neq_tag').get_text().lower():
            dropped['member'] += 1
            return None

        date_spans = [s.get_text(' ', strip=True) for s in card.select('.cM_neq_dateTime span')]
        dates = parse_dates(date_spans[0]) if date_spans else None
        if not dates:
            dropped['undated'] += 1
            self.log(f"Skipping undated card: {card.get('href')}")
            return None
        start_day, end_day = dates
        clock, _ = parse_times(date_spans[1]) if len(date_spans) > 1 else (None, None)
        start = self.combine(start_day, clock)
        end = self.combine(end_day, None) if end_day else None
        if not self.is_upcoming(start, end, has_time=clock is not None):
            dropped['past'] += 1
            return None

        title_el = card.select_one('.cM_neq_title')
        if not title_el:
            return None
        # A second line under the title ("Featuring ...") is a subtitle.
        for br in title_el.find_all('br'):
            br.replace_with('\n')
        lines = [self.clean_text(t) for t in title_el.get_text().split('\n') if self.clean_text(t)]
        if not lines:
            return None
        title, subtitle = lines[0], ' '.join(lines[1:])

        # Children of the info block after the title: venue first, type last.
        labels = [self.clean_text(s.get_text(' ')) for s in card.select('.cM_neq_info > span.c1')]
        venue_label = next((l for l in labels if 'geffen' in l.lower() or 'grand' in l.lower()), '')
        kind = labels[-1] if labels and labels[-1] != venue_label else ''
        name, address, lat, lng = self.GEFFEN if 'geffen' in venue_label.lower() else self.GRAND

        description = ' - '.join(p for p in (subtitle, kind) if p)
        return self.make_event(
            title=title,
            start=start,
            end=end,
            url=self.normalize_url(card['href'], self.BASE_URL),
            description=description,
            venue_name=name,
            address=address,
            latitude=lat,
            longitude=lng,
        )
