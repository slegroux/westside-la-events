"""
Unit tests for the Nuart Gallery scraper (shared Artlogic parser, LA shows only).

Fully offline: fetch_page is replaced with hand-built Artlogic markup. Dates are
generated relative to today.
"""
from datetime import datetime

import pytest

from src.scrapers.artlogic import NuartGalleryScraper
from tests.unit.artlogic_helpers import day, grid, item, listing, run, span

LISTING = 'https://www.nuartgallery.com/exhibitions/'


@pytest.mark.unit
def test_la_show_without_page_uses_blurb_reception_and_image_id_url(mock_geocoding_service):
    # The live forthcoming show has no link or page yet, so its URL comes from the
    # exhibition id in the image path, and the reception from the listing blurb.
    # Its grid date ("12 - 26 Dec") starts later than the reception ("Dec 5").
    text, start, end = span(14, 35)
    reception = day(7)
    blurb = (f'(SANTA MONICA) Nuart Gallery is pleased to present a solo exhibition, on view from '
             f'{reception:%b} {reception.day} through {end:%b} {end.day}, {end.year}, at the gallery’s '
             f'Bergamot Station location, with an opening reception on {reception:%A}, '
             f'{reception:%b} {reception.day}, from 3:00 - 5:00 pm.')
    pages = {LISTING: listing(grid('forthcoming_featured', item(
        'LA | Peter Stephens', text, location='LA | Santa Monica', blurb=blurb, image_id=232)))}

    events, fetched = run(NuartGalleryScraper(), pages)

    assert fetched == [LISTING]  # no link, so nothing else to fetch
    assert len(events) == 1
    e = events[0]
    assert e.title == 'Peter Stephens'  # "LA | " prefix stripped
    assert e.url == f'{LISTING}232/'
    assert e.event_date == datetime(reception.year, reception.month, reception.day, 15, 0)
    assert e.end_date == datetime(end.year, end.month, end.day)
    assert e.venue_name == 'Nüart Gallery (Bergamot Station B4)'
    assert e.region == 'westside'


@pytest.mark.unit
def test_santa_fe_shows_are_dropped(mock_geocoding_service):
    text = span(5, 30)[0]
    pages = {LISTING: listing(grid('forthcoming_featured',
        item('Santa Fe | Kevin Tolman', text, '/exhibitions/240/', location='Santa Fe | NM'),
        item('LA | Sunny Taylor', text, '/exhibitions/241/', location='LA | Santa Monica'),
        item('Santa Fe | Winter Selections | 2099', text, '/exhibitions/242/'),  # no location line
    ))}

    events, _ = run(NuartGalleryScraper(), pages)

    assert [e.title for e in events] == ['Sunny Taylor']


@pytest.mark.unit
def test_unmarked_show_is_kept(mock_geocoding_service):
    # Older LA shows carry neither the prefix nor a location line; only what is
    # positively Santa Fe is dropped.
    pages = {LISTING: listing(grid('current', item('Measured Forms', span(-5, 20)[0], '/exhibitions/230/')))}

    events, _ = run(NuartGalleryScraper(), pages)

    assert [e.title for e in events] == ['Measured Forms']


@pytest.mark.unit
def test_online_and_past_sections_are_ignored(mock_geocoding_service):
    text = span(-90, -60)[0]
    pages = {LISTING: listing(
        grid('past', item('LA | Susan Dory', text, '/exhibitions/231/', location='LA | Santa Monica')),
        grid('online', item('Red Show', text, '/exhibitions/128/')),
    )}

    events, _ = run(NuartGalleryScraper(), pages)

    assert events == []


@pytest.mark.unit
def test_page_without_grids_returns_nothing(mock_geocoding_service):
    assert run(NuartGalleryScraper(), {LISTING: '<html><body>maintenance</body></html>'})[0] == []
