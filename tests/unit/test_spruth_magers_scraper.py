"""
Unit tests for the Spruth Magers scraper (WordPress pages; Los Angeles shows
only; a month-only upcoming date is skipped, never guessed). Fully offline.
"""
from datetime import datetime

import pytest

from src.scrapers.la_galleries import SpruethMagersGalleryScraper
from tests.unit.artlogic_helpers import day, run

CURRENT = 'https://spruethmagers.com/exhibitions/'
UPCOMING = 'https://spruethmagers.com/exhibitions/upcoming/'


def tile(city, artist, title, dates, slug):
    return (f'<article id="{slug}" class="exhib-tile cell large-12 2026 {city} ">'
            f'<div class="exhib-image"><a href="https://spruethmagers.com/exhibitions/{slug}/"><img src="https://res.cloudinary.com/x/{slug}.jpg"></a></div>'
            f'<div class="cell exhib-text"><a href="https://spruethmagers.com/exhibitions/{slug}/">'
            f'<p><b>{artist}</b><br /><i>{title}</i><br />{dates}</p>'
            f'<p class="location-p">{city}</p><p>A long blurb about the show.</p>'
            f'<p class="underline">Learn more</p></a></div></article>')


def page(*tiles):
    return f'<html><body>{"".join(tiles)}</body></html>'


@pytest.mark.unit
def test_la_show_kept_other_cities_and_month_only_dates_dropped(mock_geocoding_service):
    start, end = day(-10), day(30)
    dates = f'{start:%B} {start.day}&ndash;{end:%B} {end.day}, {end.year}'
    pages = {
        CURRENT: page(
            tile('new-york', 'Thea Djordjadze', 'A well of night', dates, 'thea-new-york'),
            tile('los-angeles', 'John Baldessari', 'Sculptures', dates, 'baldessari-la')),
        UPCOMING: page(tile('los-angeles', 'George Condo', 'Paintings for an Opera', 'February&ndash;April 2099', 'condo-la')),
    }

    events, fetched = run(SpruethMagersGalleryScraper(), pages)

    assert [e.title for e in events] == ['John Baldessari: Sculptures']
    show = events[0]
    assert show.event_date == datetime(start.year, start.month, start.day)
    assert show.end_date == datetime(end.year, end.month, end.day)
    assert show.url == 'https://spruethmagers.com/exhibitions/baldessari-la/'
    assert show.description == 'A long blurb about the show.'
    assert show.region == 'westside' and show.category == 'Art'
    assert 'https://spruethmagers.com/exhibitions/thea-new-york/' not in fetched


@pytest.mark.unit
def test_page_without_tiles_returns_nothing(mock_geocoding_service):
    assert run(SpruethMagersGalleryScraper(), {CURRENT: '<html><body>x</body></html>', UPCOMING: '<html></html>'})[0] == []
