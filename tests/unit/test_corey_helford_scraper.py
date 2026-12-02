"""
Unit tests for the Corey Helford Gallery scraper.

Offline: fetch_page serves a small copy of the year show grid, whose date
lines carry the year only at the end ("December 12 - January 23, 2027").
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.corey_helford import CoreyHelfordGalleryScraper


def _show(slug, title, subtitle, dates):
    return f'''
<div class='show_grid_container corey-helford_dark_bg'>
  <div class='image_container'><a href='/shows/{slug}/info-press/'><img src='images/shows/thumbs/{slug}.jpg' /></a></div>
  <div class='info_container'><span class='title'>{title}</span><br /><hr />
    <span>{subtitle}</span><br /></div>
  <div class='date_container'>
    {dates}
  </div>
  <div class='links_container'><a href='/shows/{slug}/'>See Show</a></div>
</div>'''


def _run(grid_by_year):
    scraper = CoreyHelfordGalleryScraper()
    scraper.fetch_page = lambda url, retry=3: next(
        (f'<html><body>{g}</body></html>' for y, g in grid_by_year.items() if url.endswith(f'year:{y}/')), None)
    return scraper.scrape()


def _d(n):
    return datetime.now() + timedelta(days=n)


def _range(a, b):
    return f'{a:%B} {a.day} - {b:%B} {b.day}, {b.year}'


@pytest.mark.unit
def test_concurrent_shows_stay_separate_and_dates_parse(mock_geocoding_service):
    a, b = _d(-10), _d(25)
    grid = (_show('one', 'ARTIST ONE', 'First Title', _range(a, b))
            + _show('two', 'ARTIST TWO', '', _range(a, b)))
    e1, e2 = _run({datetime.now().year: grid})
    assert e1.title == 'ARTIST ONE: First Title' and e2.title == 'ARTIST TWO'
    assert e1.url == 'https://coreyhelfordgallery.com/shows/one/info-press/' != e2.url
    assert e1.event_date == datetime(a.year, a.month, a.day)
    assert e1.end_date == datetime(b.year, b.month, b.day)
    assert e1.image_url == 'https://coreyhelfordgallery.com/images/shows/thumbs/one.jpg'
    assert e1.is_free and e1.category == 'Art' and e1.region == 'beyond'
    assert e1.address == '571 S Anderson St, Los Angeles, CA 90033'


@pytest.mark.unit
def test_closed_shows_dropped_and_december_to_january_run_parses(mock_geocoding_service):
    # The date line's year is the end's: "December 12 - January 23, 2027" opened in 2026.
    today = datetime.now()
    grid = (_show('old', 'OLD', '', f'{_d(-80):%B} {_d(-80).day} - {_d(-30):%B} {_d(-30).day}, {_d(-30).year}')
            + _show('wrap', 'WRAP', '', f'December 12 - January 23, {today.year + 1}'))
    events = _run({today.year: grid})
    (wrap,) = events
    assert wrap.title == 'WRAP'
    assert wrap.event_date == datetime(today.year, 12, 12)
    assert wrap.end_date == datetime(today.year + 1, 1, 23)


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    assert _run({}) == []
    assert _run({datetime.now().year: '<p>Coming soon</p>'}) == []
    assert _run({datetime.now().year: _show('x', 'NODATE', '', 'To be announced')}) == []
