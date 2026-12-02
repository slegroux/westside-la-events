"""
Unit tests for the La Brea Tar Pits scraper (shared NHMLAC calendar parser).

Offline: fetch_page serves hand-built calendar pages. Dates are relative to today.
"""
import pytest

from src.scrapers.nhmlac import LaBreaTarPitsScraper
from src.utils.geo_filter import is_in_coverage_area
from tests.unit.museum_helpers import future
from tests.unit.nhmlac_helpers import card, day_block, page, through_text


def _run(*pages):
    scraper = LaBreaTarPitsScraper()
    requested = []
    served = iter(pages)

    def fetch_page(url, retry=3):
        requested.append(url)
        return next(served, None)

    scraper.fetch_page = fetch_page
    return scraper.scrape(), requested


def _tour(**kwargs):
    return card('La Brea Tar Pits Insider Tour', tag='LBTP', freq='weekly', through=through_text(future(60)),
                href='/tar-pits-insider-museum-tour', **kwargs)


@pytest.mark.unit
def test_region_follows_the_coverage_check():
    """Mid-City sits inside the Westside box today; the region must track that."""
    expected = 'westside' if is_in_coverage_area(LaBreaTarPitsScraper.VENUE_LAT,
                                                  LaBreaTarPitsScraper.VENUE_LNG) else 'beyond'
    assert LaBreaTarPitsScraper.REGION == expected


@pytest.mark.unit
def test_weekly_tour_series_lists_each_dated_departure(mock_geocoding_service):
    sat, sun = future(4), future(5)
    html = page(
        day_block(sat, _tour(times=('11:00 am',))),
        day_block(sun, _tour(times=('11:00 am', '2:30 pm'))),
    )
    events, requested = _run(html)
    assert [e.event_date for e in events] == [
        sat.replace(hour=11), sun.replace(hour=11), sun.replace(hour=14, minute=30)]
    assert len({e.url for e in events}) == 3
    assert events[0].url == f'https://tarpits.org/tar-pits-insider-museum-tour#{sat:%Y-%m-%d}T1100'
    assert events[0].title == 'La Brea Tar Pits Insider Tour'
    assert events[0].venue_name == 'La Brea Tar Pits'
    assert events[0].address == '5801 Wilshire Blvd, Los Angeles, CA 90036'
    assert events[0].region == LaBreaTarPitsScraper.REGION
    # Page 0 served; pages 1 and 2 (the cap is 3) fail and are skipped.
    assert requested == [f'https://tarpits.org/calendar?page={n}' for n in range(3)]


@pytest.mark.unit
def test_cards_from_other_museums_and_closures_are_dropped(mock_geocoding_service):
    day = future(6)
    html = page(day_block(
        day,
        card('NHM Insider Tour', tag='nhm', freq='weekly', through=through_text(future(60))),
        card('Museum Closed', tag='LBTP', times=('9:00 am',)),
        _tour(times=('11:00 am',)),
    ))
    events, _ = _run(html)
    assert [e.title for e in events] == ['La Brea Tar Pits Insider Tour']


@pytest.mark.unit
def test_ended_series_and_empty_calendar_yield_nothing(mock_geocoding_service):
    assert _run(page(day_block(future(-3), _tour(times=('11:00 am',)))))[0] == []
    assert _run()[0] == []
    assert _run('<html><body>Forbidden</body></html>')[0] == []
