"""
Unit tests for the Peter Fetterman Gallery scraper (shared Artlogic parser).

Fully offline: fetch_page is replaced with hand-built Artlogic markup. Dates are
generated relative to today.
"""
from datetime import datetime

import pytest

from src.scrapers.artlogic import PeterFettermanGalleryScraper
from src.utils.geo_filter import is_in_coverage_area
from tests.unit.artlogic_helpers import day, detail, grid, item, listing, run, span

BASE = 'https://www.peterfetterman.com'
LISTING = f'{BASE}/exhibitions/'
CURRENT_HREF = '/exhibitions/51-a-human-pace/works/'
NEXT_HREF = '/exhibitions/52-daniel-robinson/works/'


def _page(current_span, next_span):
    return listing(
        grid('current', item('A Human Pace', current_span, CURRENT_HREF, blurb='Doisneau and Ventura.', image_id=51)),
        grid('forthcoming', item('Daniel Robinson: 46 to Harmony', next_span, NEXT_HREF, blurb='New paintings...')),
        grid('past', item('Old Show', span(-300, -200)[0], '/exhibitions/1-old/works/')),
    )


@pytest.mark.unit
def test_current_and_forthcoming_shows_with_reception_from_detail_page(mock_geocoding_service):
    cur_text, cur_start, cur_end = span(-30, 60)
    nxt_text, nxt_start, nxt_end = span(10, 200)
    reception = day(10)
    detail_text = (f'On view from {nxt_text}. Opening Reception: {reception:%B} {reception.day}th, '
                   f'{reception.year}, 3 pm - 5 pm Related artist')
    pages = {
        LISTING: _page(cur_text, nxt_text),
        f'{BASE}/exhibitions/51-a-human-pace/overview/': detail('Doisneau found his Paris.'),
        f'{BASE}/exhibitions/52-daniel-robinson/overview/': detail(detail_text),
    }

    events, fetched = run(PeterFettermanGalleryScraper(), pages)

    assert [e.title for e in events] == [
        'A Human Pace', 'Daniel Robinson: 46 to Harmony',
        'Opening Reception: Daniel Robinson: 46 to Harmony']
    running, upcoming, rec = events
    # The running show has no reception: start date at midnight, closing date as end.
    assert running.event_date == datetime(cur_start.year, cur_start.month, cur_start.day)
    assert running.end_date == datetime(cur_end.year, cur_end.month, cur_end.day)
    assert running.url == f'{BASE}{CURRENT_HREF}'
    assert running.image_url.endswith('/51/p.jpg')
    # The forthcoming show stays at its start; its reception is its own event.
    assert upcoming.event_date == datetime(nxt_start.year, nxt_start.month, nxt_start.day)
    assert upcoming.end_date == datetime(nxt_end.year, nxt_end.month, nxt_end.day)
    assert rec.event_date == datetime(reception.year, reception.month, reception.day, 15, 0)
    assert rec.url == f'{upcoming.url}#opening-reception-{rec.event_date:%Y-%m-%dT%H%M}'
    assert rec.description.startswith('Opening Reception for')
    for e in events:
        assert e.price_note == 'Free admission'
        assert e.venue_name == 'Peter Fetterman Gallery (Bergamot Station A1)'
        assert e.category == 'Art' and e.is_free
        assert e.region == 'westside'
        assert is_in_coverage_area(e.latitude, e.longitude)
    # The /works/ link is swapped for /overview/, where the reception is printed.
    assert fetched[1:] == [f'{BASE}/exhibitions/51-a-human-pace/overview/',
                           f'{BASE}/exhibitions/52-daniel-robinson/overview/']


@pytest.mark.unit
def test_reception_that_already_happened_is_ignored(mock_geocoding_service):
    cur_text, cur_start, _ = span(-20, 60)
    past_reception = day(-20)
    pages = {
        LISTING: listing(grid('current', item('A Human Pace', cur_text, CURRENT_HREF))),
        f'{BASE}/exhibitions/51-a-human-pace/overview/': detail(
            f'Opening Reception: {past_reception:%B} {past_reception.day}, {past_reception.year}, 3 pm - 5 pm'),
    }

    events, _ = run(PeterFettermanGalleryScraper(), pages)

    assert len(events) == 1
    assert events[0].event_date == datetime(cur_start.year, cur_start.month, cur_start.day)


@pytest.mark.unit
def test_closed_show_in_current_section_is_dropped(mock_geocoding_service):
    pages = {LISTING: listing(grid('current', item('Closed Yesterday', span(-60, -1)[0], CURRENT_HREF)))}

    events, _ = run(PeterFettermanGalleryScraper(), pages)

    assert events == []


@pytest.mark.unit
def test_undated_show_is_skipped_not_invented(mock_geocoding_service):
    pages = {LISTING: listing(grid('forthcoming', item('Date TBA', 'Coming soon', NEXT_HREF)))}

    events, _ = run(PeterFettermanGalleryScraper(), pages)

    assert events == []


@pytest.mark.unit
def test_detail_fetches_are_capped(mock_geocoding_service):
    text = span(5, 50)[0]
    shows = [item(f'Show {i}', text, f'/exhibitions/{i}-show/works/') for i in range(10)]
    scraper = PeterFettermanGalleryScraper()
    scraper.MAX_DETAIL_FETCHES = 3

    events, fetched = run(scraper, {LISTING: listing(grid('forthcoming', *shows))})

    assert len(events) == 10
    assert len(fetched) == 1 + 3


@pytest.mark.unit
def test_detail_fetches_use_a_single_attempt_and_stop_at_the_deadline(mock_geocoding_service):
    text = span(5, 50)[0]
    shows = [item(f'Show {i}', text, f'/exhibitions/{i}-show/works/') for i in range(3)]
    scraper = PeterFettermanGalleryScraper()
    calls = []

    def fetch_page(url, retry=3):
        calls.append((url, retry))
        if url == LISTING:
            return listing(grid('forthcoming', *shows))
        return detail('x')

    scraper.fetch_page = fetch_page
    scraper.scrape()
    assert [r for u, r in calls if u != LISTING] == [1, 1, 1]

    # Budget spent right after the listing: shows are kept, detail pages skipped.
    calls.clear()
    scraper.SCRAPE_BUDGET_SECONDS = -1
    assert len(scraper.scrape()) == 3
    assert [u for u, _ in calls] == [LISTING]


@pytest.mark.unit
def test_unrecognised_or_failed_page_returns_nothing(mock_geocoding_service):
    assert run(PeterFettermanGalleryScraper(), {LISTING: '<html><body><p>Down for maintenance</p></body></html>'})[0] == []
    assert run(PeterFettermanGalleryScraper(), {})[0] == []
