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
def test_show_keeps_its_start_date_and_reception_is_its_own_event(mock_geocoding_service):
    # The live forthcoming show has no link or page yet, so its URL is the listing
    # plus a slug. Its grid date ("12 - 26 Dec") starts after the blurb's
    # reception ("Dec 5"): the show stays at its listed start, the reception is
    # a separate event.
    text, start, end = span(14, 35)
    reception = day(7)
    blurb = (f'(SANTA MONICA) Nuart Gallery is pleased to present a solo exhibition, on view from '
             f'{start:%b} {start.day} through {end:%b} {end.day}, {end.year}, at the gallery’s '
             f'Bergamot Station location, with a reception {reception:%A}, '
             f'{reception:%b} {reception.day}, from 3:00 - 5:00 pm.')
    pages = {LISTING: listing(grid('forthcoming_featured', item(
        'LA | Peter Stephens', text, location='LA | Santa Monica', blurb=blurb, image_id=232)))}

    events, fetched = run(NuartGalleryScraper(), pages)

    assert fetched == [LISTING]  # no link, so nothing else to fetch
    assert len(events) == 2
    show, rec = events
    assert show.title == 'Peter Stephens'  # "LA | " prefix stripped
    assert show.url == f'{LISTING}#peter-stephens'  # no invented /exhibitions/<id>/ page
    assert show.event_date == datetime(start.year, start.month, start.day)
    assert show.end_date == datetime(end.year, end.month, end.day)
    assert show.venue_name == 'Nüart Gallery (Bergamot Station B4)'
    assert show.region == 'westside'
    assert show.is_free and show.price_note == 'Free admission'
    # Unlabeled "reception": titled as such, never "Opening".
    assert rec.title == 'Reception: Peter Stephens'
    assert rec.event_date == datetime(reception.year, reception.month, reception.day, 15, 0)
    assert rec.end_date is None
    assert rec.url == f'{LISTING}#peter-stephens-reception-{rec.event_date:%Y-%m-%dT%H%M}'


@pytest.mark.unit
def test_closing_reception_is_titled_closing_and_far_early_reception_is_ignored(mock_geocoding_service):
    text, start, end = span(5, 60)
    closing, early = day(60), day(-30)
    blurb = (f'Closing reception: {closing:%B} {closing.day}, {closing.year}, 2 - 4 pm. '
             f'An old reception on {early:%B} {early.day}, {early.year}, 5 pm.')
    pages = {LISTING: listing(grid('current', item('Closing Show', text, '/exhibitions/230/', blurb=blurb)))}

    events, _ = run(NuartGalleryScraper(), pages)

    assert [e.title for e in events] == ['Closing Show', 'Closing Reception: Closing Show']
    assert events[0].event_date == datetime(start.year, start.month, start.day)
    assert events[1].event_date == datetime(closing.year, closing.month, closing.day, 14, 0)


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
