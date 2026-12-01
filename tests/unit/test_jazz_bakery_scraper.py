"""
Unit tests for the Jazz Bakery scraper.

Fully offline: fetch_page and prefetch_pages are replaced with hand-trimmed
copies of the /shows/ listing and a show page. Dates are relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.jazz_bakery import JazzBakeryScraper
from src.scrapers.weekly import la_now

SHOWS_URL = 'https://www.jazzbakery.org/shows/'


def _day(days):
    return (la_now() + timedelta(days=days)).strftime('%B %-d, %Y')


def _show(title, days, slug, venue='The Village Studios [Auditorium]'):
    return f'''
<div class="show">
  <div class="show-image"><img src="https://img.example/{slug}.jpg" class="show-grid-large" /></div>
  <div class="show-info">
    <div class="show-date-info"><span class="show-dow">Saturday</span>
      <span class="show-date">{_day(days)}</span></div>
    <div class="show-title-info"><p class="show-title">{title}</p></div>
    <div class="show-location-time"><span class="show-location">{venue}</span></div>
  </div>
  <div class="show-ctas">
    <a href="https://events.humanitix.com/{slug}" class="button">Tickets</a>
    <a href="https://www.jazzbakery.org/event/{slug}/" class="button">Info</a>
  </div>
</div>'''


def _listing(*shows):
    return f'<html><body><div class="show-wrapper">{"".join(shows)}</div></body></html>'


def _detail(time='8:00 pm', price='$50 GA', street='1616 Butler Ave'):
    return f'''<html><body>
<span class="show-time d-block">{time}</span>
<p class="wp-block-paragraph">A great trio.</p>
<div class="show-fineprint"><p><strong>LOCATION</strong>
<span class="d-block"><strong>The Village Studios [Auditorium]</strong></span>
<span class="d-block">{street}</span><span class="d-block"></span>
<span class="d-block">West Los Angeles, CA 90023</span></p>
<p><strong>{price}</strong></p></div></body></html>'''


def _run(listing, details=None):
    details = details or {}
    scraper = JazzBakeryScraper()
    scraper.fetch_page = lambda url, retry=3: listing if url == SHOWS_URL else details.get(url)
    scraper.prefetch_pages = lambda urls, max_concurrent=5: None
    return scraper.scrape()


@pytest.mark.unit
def test_show_gets_time_price_and_village_location(mock_geocoding_service):
    info = 'https://www.jazzbakery.org/event/trio/'
    events = _run(_listing(_show('Kurt Trio', 20, 'trio')), {info: _detail()})

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Kurt Trio'
    assert e.event_date.date() == (la_now() + timedelta(days=20)).date()
    assert (e.event_date.hour, e.event_date.minute) == (20, 0)
    assert e.price == 50.0 and not e.is_free and e.price_note == ''
    assert e.category == 'Music'
    assert e.url == info
    assert e.venue_name == 'The Village Studios [Auditorium]'
    # The site prints the wrong ZIP; the scraper's own address is used.
    assert e.address == '1616 Butler Ave, Los Angeles, CA 90025'
    assert abs(e.latitude - 34.0451869) < 1e-6
    assert e.region == 'westside'
    assert e.image_url == 'https://img.example/trio.jpg'


@pytest.mark.unit
def test_past_show_is_dropped(mock_geocoding_service):
    events = _run(_listing(_show('Old Show', -3, 'old'), _show('New Show', 9, 'new')))

    assert [e.title for e in events] == ['New Show']


@pytest.mark.unit
def test_show_page_failure_keeps_listing_date_without_time(mock_geocoding_service):
    """The listing's date is real; with no show page the time stays unknown (midnight)."""
    events = _run(_listing(_show('Trio', 12, 'trio')))

    assert len(events) == 1
    e = events[0]
    assert (e.event_date.hour, e.event_date.minute) == (0, 0)
    assert e.price is None and e.price_note == ''


@pytest.mark.unit
def test_undated_show_is_skipped(mock_geocoding_service):
    broken = _show('No Date', 5, 'nodate').replace(_day(5), 'TBA')

    events = _run(_listing(broken, _show('Dated', 6, 'dated')))

    assert [e.title for e in events] == ['Dated']


@pytest.mark.unit
@pytest.mark.parametrize('page', ['<html><body><h1>Upcoming Performances</h1></body></html>', None])
def test_empty_or_unfetchable_page_returns_nothing(mock_geocoding_service, page):
    assert _run(page) == []


@pytest.mark.unit
def test_off_site_show_without_an_address_keeps_no_village_address(mock_geocoding_service):
    """Regression: a non-Village show with no address was pinned at the Village Studios."""
    # No show page was fetched, so the address is unknown.
    events = _run(_listing(_show('Away Trio', 12, 'away', venue='Santa Monica Hall')))

    (e,) = events
    assert e.venue_name == 'Santa Monica Hall'
    assert '1616 Butler' not in e.address
    assert e.address == ''
    assert e.latitude != 34.0451869


@pytest.mark.unit
def test_sold_out_and_free_and_ga_price(mock_geocoding_service):
    sold = 'https://www.jazzbakery.org/event/sold/'
    free = 'https://www.jazzbakery.org/event/free/'
    multi = 'https://www.jazzbakery.org/event/multi/'
    events = _run(_listing(_show('Sold', 10, 'sold'), _show('Free', 11, 'free'), _show('Multi', 12, 'multi')), {
        sold: _detail(price='SOLD OUT'),
        free: _detail(price='FREE'),
        multi: _detail(price='$20 Student / $50 GA'),
    })

    by_title = {e.title: e for e in events}
    assert by_title['Sold'].price is None and by_title['Sold'].price_note == 'Sold out'
    assert by_title['Free'].is_free and by_title['Free'].price is None
    assert by_title['Multi'].price == 50.0 and not by_title['Multi'].is_free


@pytest.mark.unit
def test_bad_clock_on_a_show_page_drops_no_other_show(mock_geocoding_service):
    """Regression: '8:75 pm' raised in replace() and emptied the whole scrape."""
    bad = 'https://www.jazzbakery.org/event/bad/'
    events = _run(_listing(_show('Bad Clock', 10, 'bad'), _show('Fine', 11, 'fine')),
                  {bad: _detail(time='8:75 pm'),
                   'https://www.jazzbakery.org/event/fine/': _detail()})

    assert [e.title for e in events] == ['Bad Clock', 'Fine']
    assert (events[0].event_date.hour, events[0].event_date.minute) == (0, 0)
    assert events[1].event_date.hour == 20

