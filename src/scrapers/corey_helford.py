"""
Scraper for Corey Helford Gallery (Boyle Heights / Arts District edge).
Source: https://coreyhelfordgallery.com/shows/corey-helford/year:<YYYY>/

Beyond the Westside. The year's show grid is hand-built HTML: one
`.show_grid_container` per show with a title, an optional subtitle, a date line
("December 12 - January 23, 2027": only the end carries a year) and links.
The gallery shows several solo shows at once, so shows share a date line and
each is told apart by its own page URL. The page publishes dates only, no
reception times, so only the shows themselves are produced, kept while on view.
This year's page is read, plus next year's (when it exists) and, early in the
year, last year's.
"""
from datetime import datetime
from typing import List

from .artlogic import parse_date_range
from .base import BaseScraper
from .beyond_galleries import BeyondGalleryMixin
from src.data.models import Event


class CoreyHelfordGalleryScraper(BeyondGalleryMixin, BaseScraper):
    """Scraper for Corey Helford Gallery's year show grid."""

    VENUE_NAME = 'Corey Helford Gallery'
    VENUE_ADDRESS = '571 S Anderson St, Los Angeles, CA 90033'
    VENUE_LAT = 34.0392559
    VENUE_LNG = -118.2243705

    BASE_URL = 'https://coreyhelfordgallery.com'
    YEAR_URL = BASE_URL + '/shows/corey-helford/year:{year}/'

    def __init__(self):
        super().__init__('Corey Helford Gallery')
        self.base_url = self.BASE_URL

    def scrape(self) -> List[Event]:
        self.log("Starting scrape of Corey Helford Gallery...")
        today = datetime.now()
        # A show that opened late last year can still be on view, and it stays
        # on last year's page; next year's page may not exist yet (a failed
        # fetch is skipped). Past shows are dropped by date either way.
        years = [today.year + 1, today.year, today.year - 1]
        events: List[Event] = []
        seen = set()
        for year in years:
            html = self.fetch_page(self.YEAR_URL.format(year=year), retry=1)
            if not html:
                self.log(f"No show grid for {year}")
                continue
            for grid in self.parse_html(html).select('.show_grid_container'):
                try:
                    built = self._build_events(grid)
                except Exception as e:
                    self.log(f"  x error building a show: {e}")
                    continue
                for event in built:
                    if event.url not in seen:
                        seen.add(event.url)
                        events.append(event)
        self.log(f"Scraped {len(events)} show(s) on view or coming up")
        return events

    def _build_events(self, grid) -> List[Event]:
        title_el = grid.select_one('.info_container .title')
        title = self.clean_text(title_el.get_text(' ')) if title_el else ''
        if not title:
            return []
        subtitle = next(
            (self.clean_text(s.get_text(' ')) for s in grid.select('.info_container span:not(.title)')
             if self.clean_text(s.get_text(' '))), '')
        date_el = grid.select_one('.date_container')
        span = parse_date_range(self.clean_text(date_el.get_text(' ')) if date_el else '')
        if not span:
            self.log(f"  - no parseable dates, skipping: {title}")
            return []
        start, end = span

        link = grid.select_one('a[href]')
        if not link:
            self.log(f"  - no show page, skipping: {title}")
            return []
        url = self.normalize_url(link['href'], self.BASE_URL)
        image = grid.select_one('.image_container img')
        full_title = f'{title}: {subtitle}' if subtitle else title
        return self.show_events(
            title=full_title,
            description=f'{full_title}, at Corey Helford Gallery through {end:%B %-d, %Y}.',
            start=start,
            end=end,
            url=url,
            image_url=self.normalize_url(image['src'], self.BASE_URL) if image and image.get('src') else '',
        )
