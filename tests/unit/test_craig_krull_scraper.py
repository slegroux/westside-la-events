"""
Unit tests for the Craig Krull Gallery scraper (Bergamot Station B3) and the
date/time parsers it shares with the Richard Heller scraper.

Fully offline: fetch_page and prefetch_pages are replaced with hand-built
copies of the Squarespace listing pages and show pages. Dates are generated
relative to today.
"""
from datetime import date, datetime, time, timedelta

import pytest

from src.scrapers.bergamot_squarespace import (
    CraigKrullGalleryScraper, parse_date_range, parse_time_span)

BASE = 'https://www.craigkrullgallery.com'
CURRENT, NEXT, FUTURE = CraigKrullGalleryScraper.LISTING_URLS


def _d(dt, pad=True):
    return f"{dt.strftime('%B')} {dt.day:02d}" if pad else f"{dt.strftime('%B')} {dt.day}"


def _span(start, end):
    """Listing text: the start date carries no year."""
    return f"{_d(start)} – {_d(end)}, {end.year}"


def _listing_item(names, span, slug=None):
    link = f'<a class="sqs-block-image-link" href="{BASE}/{slug}"></a>' if slug else ''
    heads = ''.join(f'<h3>{n}</h3>' for n in names)
    return (f'{link}<div class="sqs-block-image"><img data-src="https://img.example/{slug}.jpg"/></div>'
            f'<div class="sqs-html-content">{heads}<p>{span}</p></div>')


def _listing(*items):
    nav = '<div class="sqs-html-content"><p>PAST</p><p>CURRENT</p></div>'
    return f'<html><body>{nav}{"".join(items)}</body></html>'


def _detail(span, gatherings=(), bio='x ' * 100):
    rows = ''.join(f'<p>{label}</p><p>{when}</p>' for label, when in gatherings)
    return (f'<html><body><div class="sqs-html-content"><p>{span}</p>{rows}</div>'
            f'<div class="sqs-html-content"><p>{bio}</p></div></body></html>')


def _day(offset):
    return (datetime.now() + timedelta(days=offset)).replace(
        hour=0, minute=0, second=0, microsecond=0)


def _run(pages, scraper=None):
    """Serve pages[url]; record prefetched URLs on the scraper."""
    scraper = scraper or CraigKrullGalleryScraper()
    scraper.fetched = []
    scraper.fetch_page = lambda url, retry=3: pages.get(url)
    scraper.prefetch_pages = lambda urls, max_concurrent=5: scraper.fetched.extend(urls)
    return scraper.scrape(), scraper


# --- shared parsers -------------------------------------------------------

@pytest.mark.unit
def test_date_range_derives_start_year_only_from_end():
    assert parse_date_range('November 07 – January 09, 2027') == (date(2026, 11, 7), date(2027, 1, 9))
    assert parse_date_range('October 31 - December 12, 2026') == (date(2026, 10, 31), date(2026, 12, 12))
    assert parse_date_range('January 9 - 23, 2027') == (date(2027, 1, 9), date(2027, 1, 23))
    assert parse_date_range('Dec 12, 2026 - Jan 9, 2027') == (date(2026, 12, 12), date(2027, 1, 9))


@pytest.mark.unit
@pytest.mark.parametrize('text', [
    'November 07 – January 09',      # end year missing: never guessed
    'Coming soon', '', 'Smarch 3 - 9, 2027',
    'March 20 - March 10, 2027',          # ends before it starts
])
def test_date_range_rejects_unusable_text(text):
    assert parse_date_range(text) is None


@pytest.mark.unit
def test_time_span_variants():
    assert parse_time_span('4 – 6 PM') == (time(16, 0), time(18, 0))
    assert parse_time_span('3:30 PM') == (time(15, 30), None)
    assert parse_time_span('11 - 1 PM') == (time(11, 0), time(13, 0))
    assert parse_time_span('11 AM – 1 PM') == (time(11, 0), time(13, 0))
    assert parse_time_span('12:30 pm') == (time(12, 30), None)
    assert parse_time_span('Saturday') is None


# --- scraper --------------------------------------------------------------

@pytest.mark.unit
def test_shows_from_all_three_listings(mock_geocoding_service):
    pages = {
        CURRENT: _listing(_listing_item(['Isaac Loría', 'Ojalá'],
                                        _span(_day(-10), _day(30)), 'isaac-loria-ojala')),
        NEXT: _listing(_listing_item(['En mi vida:', 'LA Chicano Artists'],
                                     _span(_day(50), _day(100)))),
        FUTURE: _listing(_listing_item(['Kelly Berg'], _span(_day(110), _day(150)))),
        f'{BASE}/isaac-loria-ojala': _detail(_span(_day(-10), _day(30)), bio='Bio text. ' * 30),
    }

    events, scraper = _run(pages)

    assert [e.title for e in events] == [
        'Isaac Loría: Ojalá', 'En mi vida: LA Chicano Artists', 'Kelly Berg']
    show, nxt, fut = events
    assert show.event_date == _day(-10) and show.end_date == _day(30)
    assert show.url == f'{BASE}/isaac-loria-ojala'
    assert show.description.startswith('Bio text.')
    assert show.image_url == 'https://img.example/isaac-loria-ojala.jpg'
    assert show.venue_name == 'Craig Krull Gallery (Bergamot Station B3)'
    assert show.region == 'westside' and show.category == 'Art'
    assert show.price is None and show.is_free and show.price_note == 'Free admission'
    # Shows with no page of their own get a fragment URL from the page they are on.
    assert nxt.url == f'{NEXT}#en-mi-vida-la-chicano-artists'
    assert fut.url == f'{FUTURE}#kelly-berg'
    # Only the linked show's page is fetched.
    assert scraper.fetched[3:] == [f'{BASE}/isaac-loria-ojala']


@pytest.mark.unit
def test_upcoming_reception_and_talk_become_events_shared_across_shows(mock_geocoding_service):
    start = _day(10)
    end = _day(70)
    when = f'{_d(start)}, 4 – 6 PM'
    talk = f'{_d(start)}, 3:30 PM'
    pages = {
        CURRENT: _listing(
            _listing_item(['Ann Chamberlin', 'Mixed Messages'], _span(start, end), 'ann'),
            _listing_item(['Robert Ginder', 'Nabe'], _span(start, end), 'robert')),
        f'{BASE}/ann': _detail(_span(start, end),
                               [('Artist Talk', talk), ('Opening Reception', when)]),
        f'{BASE}/robert': _detail(_span(start, end),
                                  [('Artist Talk', talk), ('Opening Reception', when)]),
    }

    events, _ = _run(pages)

    shows = [e for e in events if e.end_date == end]
    gatherings = {e.title: e for e in events if e.end_date != end}
    assert len(shows) == 2
    # The shared reception and talk are one event each, not one per show.
    assert set(gatherings) == {
        'Opening Reception: Ann Chamberlin, Robert Ginder',
        'Artist Talk: Ann Chamberlin, Robert Ginder',
    }
    reception = gatherings['Opening Reception: Ann Chamberlin, Robert Ginder']
    assert reception.event_date == start.replace(hour=16)
    assert reception.end_date == start.replace(hour=18)
    assert reception.url == f'{BASE}/ann#opening-reception-{start:%Y-%m-%d}T1600'
    talk_event = gatherings['Artist Talk: Ann Chamberlin, Robert Ginder']
    assert talk_event.event_date == start.replace(hour=15, minute=30)
    assert talk_event.end_date is None
    assert talk_event.url != reception.url


@pytest.mark.unit
def test_single_show_reception_uses_full_title(mock_geocoding_service):
    start, end = _day(5), _day(60)
    pages = {
        CURRENT: _listing(_listing_item(['Solo', 'The Show'], _span(start, end), 'solo')),
        f'{BASE}/solo': _detail(_span(start, end),
                                [('Opening Reception', f'{_d(start)}, 6 PM')]),
    }
    events, _ = _run(pages)
    assert {e.title for e in events} == {'Solo: The Show', 'Opening Reception: Solo: The Show'}


@pytest.mark.unit
def test_past_reception_and_timeless_reception_stay_out(mock_geocoding_service):
    start, end = _day(-20), _day(40)
    pages = {
        CURRENT: _listing(_listing_item(['Solo', 'Show'], _span(start, end), 'solo')),
        # The reception is over; the talk states a date but no time.
        f'{BASE}/solo': _detail(_span(start, end), [
            ('Opening Reception', f'{_d(start)}, 4 – 6 PM'),
            ('Artist Talk', f'{_d(_day(10))}')]),
    }
    events, _ = _run(pages)
    assert [e.title for e in events] == ['Solo: Show']  # stored as a date range only


@pytest.mark.unit
def test_gathering_outside_the_show_window_is_skipped(mock_geocoding_service):
    # A stale year-less "Opening Reception" from an earlier show would roll to
    # next year, long after this show closed; a talk after closing is no better.
    start, end = _day(10), _day(70)
    stale = _day(-120)
    pages = {
        CURRENT: _listing(_listing_item(['Solo', 'Show'], _span(start, end), 'solo')),
        f'{BASE}/solo': _detail(_span(start, end), [
            ('Opening Reception', f'{_d(stale)}, 4 – 6 PM'),
            ('Artist Talk', f'{_d(_day(90))}, 3 PM'),
            ('Closing Reception', f'{_d(_day(60))}, 3 PM')]),
    }
    events, _ = _run(pages)
    assert {e.title for e in events} == {'Solo: Show', 'Closing Reception: Solo: Show'}


@pytest.mark.unit
def test_closed_show_is_dropped_and_not_fetched(mock_geocoding_service):
    pages = {
        CURRENT: _listing(_listing_item(['Old', 'Show'], _span(_day(-90), _day(-1)), 'old')),
        f'{BASE}/old': _detail('x'),
    }
    events, scraper = _run(pages)
    assert events == []
    assert f'{BASE}/old' not in scraper.fetched


@pytest.mark.unit
def test_detail_fetches_are_capped(mock_geocoding_service):
    class Capped(CraigKrullGalleryScraper):
        MAX_DETAIL_FETCHES = 2

    items = [_listing_item([f'Artist {i}', 'Show'], _span(_day(1), _day(30)), f'a{i}')
             for i in range(5)]
    pages = {CURRENT: _listing(*items)}
    pages.update({f'{BASE}/a{i}': _detail('x') for i in range(5)})

    events, scraper = _run(pages, Capped())

    assert len(events) == 5  # every show is still listed
    assert scraper.fetched[3:] == [f'{BASE}/a0', f'{BASE}/a1']


@pytest.mark.unit
def test_failed_detail_page_still_yields_the_show(mock_geocoding_service):
    pages = {CURRENT: _listing(_listing_item(['Solo', 'Show'], _span(_day(1), _day(30)), 'solo'))}
    events, _ = _run(pages)
    assert [e.title for e in events] == ['Solo: Show']
    assert events[0].description.startswith('Exhibition at Craig Krull Gallery')


@pytest.mark.unit
def test_empty_or_unrecognised_pages(mock_geocoding_service):
    assert _run({})[0] == []
    undated = _listing(_listing_item(['Artist'], 'Coming soon', 'x'))
    assert _run({CURRENT: undated, NEXT: '<html></html>'})[0] == []
