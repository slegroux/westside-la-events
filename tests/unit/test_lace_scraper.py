"""
Unit tests for the LACE scraper.

Offline: fetch_page serves small copies of the WordPress events archive, whose
posts are plain-text excerpts (title, date line, venue, address). Dates are
relative to today.
"""
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

from src.scrapers.lace import LACEScraper


def _post(slug, title, text):
    return f'''
<article class="post entry"><header class="entry-header"><h2 class="entry-title">
<a class="entry-title-link" href="https://welcometolace.org/lace/{slug}/">{title}</a></h2></header>
<div class="entry-content"><a class="entry-image-link" href="x"><img class="entry-image" src="https://img.example/{slug}.png"></a>
<p>{title}
{text}
Prose line ... <a class="more-link" href="x">[Read More]</a></p></div></article>'''


def _run(*posts, page2=None):
    scraper = LACEScraper()
    pages = {LACEScraper.EVENTS_URL: '<html><main>' + ''.join(posts) + '</main></html>'}
    if page2:
        pages[LACEScraper.EVENTS_URL + 'page/2/'] = '<html><main>' + page2 + '</main></html>'
    scraper.fetch_page = lambda url, retry=3: pages.get(url)
    # Off-site events are geocoded from their address; keep that offline. The
    # geocoder is shared across tests, so patch it only for this scrape.
    with patch.object(scraper.geocoding_service, 'geocode_with_fallback',
                      lambda addr, venue_name='': (34.1136, -118.2772)):
        return scraper.scrape()


def _fmt(d):
    return f'{d:%B} {d.day}, {d.year}'


def _day(n):
    return datetime.now().date() + timedelta(days=n)


@pytest.mark.unit
def test_timed_offsite_event(mock_geocoding_service):
    d = _day(12)
    (e,) = _run(_post('fool', 'FOOL 4 U', f'{d:%A}, {_fmt(d)},  7–10 PM\nPhilosophical Research Society\n'
                                          '3910 Los Feliz Blvd, Los Angeles, CA 90027\nCash bar'))
    assert e.title == 'FOOL 4 U'
    assert e.event_date == datetime(d.year, d.month, d.day, 19, 0)
    assert e.end_date == datetime(d.year, d.month, d.day, 22, 0)
    assert e.venue_name == 'Philosophical Research Society'
    assert e.address == '3910 Los Feliz Blvd, Los Angeles, CA 90027'
    assert e.description == 'Cash bar Prose line'
    assert e.url == 'https://welcometolace.org/lace/fool/'
    assert e.image_url == 'https://img.example/fool.png'
    assert e.category == 'Art' and e.region == 'beyond' and e.price_note == ''


@pytest.mark.unit
def test_zipless_address_is_geocoded_and_out_of_state_post_skipped(mock_geocoding_service):
    d = _day(9)
    events = _run(
        _post('ny', 'Brooklyn Show', f'{_fmt(d)}, 7 PM\nSome Space\n159 Pioneer St, Brooklyn, NY 11231\nText'),
        _post('sunset', 'Sunset Show', f'{_fmt(d)}, 8 PM\nA Venue\n6464 Sunset Blvd., Los Angeles, CA\nText'),
    )
    (e,) = events
    assert e.title == 'Sunset Show'
    assert e.venue_name == 'A Venue' and e.address == '6464 Sunset Blvd., Los Angeles, CA'
    assert (e.latitude, e.longitude) == (34.1136, -118.2772)  # geocoded, not LACE's own point


@pytest.mark.unit
def test_time_formats_and_ranges(mock_geocoding_service):
    d1, d2 = _day(5), _day(6)
    start, end = _day(20), _day(22)
    at_time, morning, multi = _run(
        _post('a', 'At Time', f'{_fmt(d1)} at 6 PM\nSomewhere\n1 Main St, Los Angeles, CA 90028'),
        _post('b', 'Morning Range', f'{_fmt(d2)}, 10–3 PM\nCal State LA\n5151 State University Drive, Los Angeles, CA 90032'),
        _post('c', 'Festival', f'{start:%B} {start.day}–{end.day}, {end.year}\nPlummer Park\n'
                               '1166 N Vista St, West Hollywood, CA, 90046'),
    )
    assert at_time.event_date.hour == 18 and at_time.end_date is None
    assert (morning.event_date.hour, morning.end_date.hour) == (10, 15)
    assert multi.event_date == datetime(start.year, start.month, start.day)
    assert multi.end_date == datetime(end.year, end.month, end.day)


@pytest.mark.unit
def test_post_without_address_uses_lace_and_skips_past_and_undated(mock_geocoding_service):
    events = _run(
        _post('home', 'At LACE', f'{_fmt(_day(9))}, 2–5 PM'),
        _post('past', 'Past Event', f'{_fmt(_day(-9))}, 2–5 PM\nElsewhere\n1 A St, Los Angeles, CA 90028'),
        _post('none', 'No Date', 'Join us soon\nSomewhere'),
    )
    assert [e.title for e in events] == ['At LACE']
    assert events[0].address == '6522 Hollywood Blvd, Los Angeles, CA 90028'
    assert abs(events[0].latitude - 34.1015079) < 1e-6


@pytest.mark.unit
def test_second_page_is_read_and_empty_page_yields_nothing(mock_geocoding_service):
    past = _post('old', 'Past Event', f'{_fmt(_day(-9))}, 2–5 PM')
    events = _run(past, page2=_post('p2', 'Page Two', f'{_fmt(_day(7))}, 2–5 PM'))
    assert [e.title for e in events] == ['Page Two']
    scraper = LACEScraper()
    scraper.fetch_page = lambda url, retry=3: '<html><body>Not found</body></html>'
    assert scraper.scrape() == []
