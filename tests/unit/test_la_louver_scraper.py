"""
Unit tests for the L.A. Louver scraper (ColdFusion HTML + ArtlogicGalleryScraper).

Fully offline: fetch_page is replaced with trimmed hand-built copies of now.cfm
and an exhibition page. Dates are generated relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.la_louver import LALouverScraper

NOW_URL = 'https://www.lalouver.com/now.cfm'


def _day(days):
    return (datetime.now() + timedelta(days=days)).date()


def _range(start, end):
    return f'{start.day} {start:%b} - {end.day} {end:%b %Y}'


def _card(show_id, title, details):
    return f'''
<div class="col span_1_of_3">
  <div class="main-exhibition-wrapper"><a href="/exhibition.cfm?tExhibition_id={show_id}">
    <img src="html/gallery-history-images/square-thumb/show{show_id}.jpg" alt="x" /></a></div>
  <div class="exhibition-title"><a href="/exhibition.cfm?tExhibition_id={show_id}">{title}</a></div>
  <div class="exhibition-details">{details}</div>
</div>'''


def _now_page(cards, elsewhere=''):
    return f'''<html><body><div class="content-wrapper">
<div class="section group">{cards}</div>
<div class="content-headers">Exhibitions elsewhere</div>
<div class="section group">{elsewhere}</div>
</div></body></html>'''


LOAN = '''
<div class="col4 span_1_of_4">
  <div class="secondary-exhibition-wrapper"><a href="/exhibition.cfm?tExhibition_id=2857"><img src="x.jpg"/></a></div>
  <div class="secondary-exhibition-title"><a href="/exhibition.cfm?tExhibition_id=2857">Shelter from the Storm</a></div>
  <div class="secondary-exhibition-details">National Academy of Design<br>New York, NY<br>17 Sep 2026 - 16 Jan 2027</div>
</div>'''


def _detail(text):
    return f'''<html><body><div class="exhibition-title-page">x</div>
<div class="col-artist2 span_1_of_2"><span class="datesanddetails">8 Dec - 18 Dec 2026<br>
GALLERY PUBLIC DAYS<br>Open hours: 10am - 6pm</span></div>
<div class="col-artist2 span_1_of_2">{text}</div></body></html>'''


def _run(now_html, details=None):
    s = LALouverScraper()
    fetched = []

    def fetch_page(url, retry=3):
        fetched.append(url)
        if url == NOW_URL:
            return now_html
        return (details or {}).get(url)

    s.fetch_page = fetch_page
    return s.scrape(), fetched


@pytest.mark.unit
def test_show_and_reception_from_detail_page(mock_geocoding_service):
    start, end = _day(5), _day(15)
    url = 'https://www.lalouver.com/exhibition.cfm?tExhibition_id=2861'
    text = (f'The exhibition will be on view to the public <b>{start:%B} {start.day} - {end.day}</b>, '
            f'with a reception for the artists on <b>{start:%A, %B} {start.day}, 6-8 pm</b>. '
            'Exhibiting together for the first time.')
    page = _now_page(
        _card(2861, 'Dion Johnson and Matt Wedel', _range(start, end)),
        elsewhere=LOAN)
    events, fetched = _run(page, {url: _detail(text)})

    assert fetched == [NOW_URL, url]  # one listing fetch, one detail fetch
    show, reception = events
    assert show.title == 'Dion Johnson and Matt Wedel'
    assert show.event_date == datetime(start.year, start.month, start.day)
    assert show.end_date == datetime(end.year, end.month, end.day)
    assert show.url == url
    assert show.category == 'Art' and show.is_free
    assert show.image_url == 'https://www.lalouver.com/html/gallery-history-images/square-thumb/show2861.jpg'
    assert (show.latitude, show.longitude) == (LALouverScraper.VENUE_LAT, LALouverScraper.VENUE_LNG)
    assert show.region == 'westside'

    assert reception.title == 'Reception: Dion Johnson and Matt Wedel'
    assert reception.event_date == datetime(start.year, start.month, start.day, 18, 0)
    assert reception.end_date is None
    assert reception.url.startswith(f'{url}#reception-{start:%Y-%m-%d}T1800')


@pytest.mark.unit
def test_two_line_title_and_no_reception_text(mock_geocoding_service):
    start, end = _day(2), _day(9)
    url = 'https://www.lalouver.com/exhibition.cfm?tExhibition_id=2860'
    page = _now_page(_card(2860, 'Don Suggs\nFace-off, Again (2026)', _range(start, end)))
    events, _ = _run(page, {url: _detail('A solo show of new paintings.')})
    (show,) = events
    assert show.title == 'Don Suggs: Face-off, Again (2026)'


@pytest.mark.unit
def test_shows_held_elsewhere_are_dropped(mock_geocoding_service):
    start, end = _day(2), _day(9)
    page = _now_page(
        _card(2858, 'Gajin Fujita at the ADAA Fair',
              f'Park Avenue Armory<br>\nNew York, NY<br>\n{_range(start, end)}'),
        elsewhere=LOAN)
    events, fetched = _run(page)
    assert events == []
    assert fetched == [NOW_URL]  # nothing worth a detail fetch


@pytest.mark.unit
def test_past_and_unparseable_shows_are_dropped(mock_geocoding_service):
    page = _now_page(
        _card(1, 'Finished Show', _range(_day(-20), _day(-5)))
        + _card(2, 'Appointment Only',
                'On view to the public 2 - 6 Nov and by appointment through 18 Dec')
        + _card(3, 'Opens Later', 'Opening soon'))
    events, fetched = _run(page)
    assert events == []
    assert fetched == [NOW_URL]


@pytest.mark.unit
def test_failed_detail_fetch_keeps_the_show(mock_geocoding_service):
    start, end = _day(3), _day(10)
    events, _ = _run(_now_page(_card(7, 'Quiet Show', _range(start, end))))
    assert [e.title for e in events] == ['Quiet Show']


@pytest.mark.unit
def test_empty_or_unrecognised_page_returns_nothing(mock_geocoding_service):
    assert _run(_now_page(''))[0] == []
    assert _run('<html><body><p>Maintenance</p></body></html>')[0] == []
    assert _run(None)[0] == []
