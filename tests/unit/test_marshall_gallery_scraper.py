"""
Unit tests for the Marshall Gallery scraper (shared Artlogic parser).

Fully offline: fetch_page is replaced with hand-built Artlogic markup. Dates are
generated relative to today.
"""
from datetime import datetime

import pytest

from src.scrapers.artlogic import MarshallGalleryScraper
from tests.unit.artlogic_helpers import day, detail, grid, item, listing, run, span

BASE = 'https://marshallgallery.art'
LISTING = f'{BASE}/exhibitions/'


@pytest.mark.unit
def test_subtitle_joins_title_and_yearless_reception_takes_year_from_show(mock_geocoding_service):
    text, start, end = span(20, 80)
    reception = day(20)
    # The site prints the reception as "Sat. January 30th - 4:00 - 7:00 pm": no year,
    # a start time without am/pm, and an ordinal day.
    reception_text = (f'Opening Reception: Sat. {reception:%B} {reception.day}th - 4:00 - 7:00 pm '
                      f'An exhibition of three projects.')
    pages = {
        LISTING: listing(grid('forthcoming', item(
            'Ryan McIntosh, Rachel Phillips', text, '/exhibitions/67-through-another-lens/',
            subtitle='Through Another Lens', blurb='An exhibition of three projects...'))),
        f'{BASE}/exhibitions/67-through-another-lens/': detail(reception_text),
    }

    events, fetched = run(MarshallGalleryScraper(), pages)

    assert len(events) == 2
    e, rec = events
    assert e.title == 'Ryan McIntosh, Rachel Phillips: Through Another Lens'
    assert e.event_date == datetime(start.year, start.month, start.day)
    assert rec.title == 'Opening Reception: Ryan McIntosh, Rachel Phillips: Through Another Lens'
    assert rec.event_date == datetime(reception.year, reception.month, reception.day, 16, 0)
    assert e.end_date == datetime(end.year, end.month, end.day)
    assert e.venue_name == 'Marshall Gallery (Bergamot Station A6)'
    # Marshall pages are not under /works/, so the show URL is fetched as-is.
    assert fetched == [LISTING, f'{BASE}/exhibitions/67-through-another-lens/']


@pytest.mark.unit
def test_show_without_reception_uses_start_date(mock_geocoding_service):
    text, start, end = span(-10, 50)
    pages = {
        LISTING: listing(grid('current', item('James Nizam', text, '/exhibitions/66-james-nizam/', subtitle='Fata Morgana'))),
        f'{BASE}/exhibitions/66-james-nizam/': detail('Marshall Gallery is pleased to present James Nizam.'),
    }

    events, _ = run(MarshallGalleryScraper(), pages)

    assert [e.title for e in events] == ['James Nizam: Fata Morgana']
    assert events[0].event_date == datetime(start.year, start.month, start.day)


@pytest.mark.unit
def test_yearless_start_date_rolls_back_across_new_year(mock_geocoding_service):
    # "20 Nov - 9 Jan 2027": the start is the year before the stated end year.
    pages = {LISTING: listing(grid('current', item('Winter Show', '20 Nov - 9 Jan 2099', '/exhibitions/70-winter/')))}

    events, _ = run(MarshallGalleryScraper(), pages)

    assert len(events) == 1
    assert events[0].event_date == datetime(2098, 11, 20)
    assert events[0].end_date == datetime(2099, 1, 9)


@pytest.mark.unit
def test_past_section_and_closed_shows_are_ignored(mock_geocoding_service):
    pages = {LISTING: listing(
        grid('current', item('Closed', span(-90, -2)[0], '/exhibitions/1-closed/')),
        grid('past', item('Ancient', span(-400, -300)[0], '/exhibitions/2-ancient/')),
    )}

    events, _ = run(MarshallGalleryScraper(), pages)

    assert events == []


@pytest.mark.unit
def test_empty_listing_returns_nothing(mock_geocoding_service):
    assert run(MarshallGalleryScraper(), {LISTING: listing()})[0] == []
