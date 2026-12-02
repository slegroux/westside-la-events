"""
Unit tests for the Museum of Tolerance scraper.

Offline: fetch_page/prefetch_pages are replaced with trimmed copies of the
HubSpot listing cards and detail pages. Dates are generated relative to today
(naive LA-local, no PST/PDT dependence).
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers import museum_of_tolerance as mot
from src.scrapers.museum_of_tolerance import MuseumOfToleranceScraper

LISTING = MuseumOfToleranceScraper.EVENTS_URL
BASE = MuseumOfToleranceScraper.BASE_URL


def _future(days, hour=14):
    return (datetime.now() + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0)


def _label(dt, year=None):
    """'Sunday, December 6, 2026 • 2:00 PM' (the weekday is the real one)."""
    hour = dt.hour % 12 or 12
    meridiem = 'PM' if dt.hour >= 12 else 'AM'
    return (f"{dt:%A}, {dt:%B} {dt.day}, {year or dt.year} • {hour}:{dt.minute:02d} {meridiem}")


def _card(slug, title, label, kind='Speaker Series'):
    return f'''
<div class="filter-card col-lg-6"><div class="c-card">
  <a class="event-card-image" style="background-image: url('https://img.example/{slug}.jpg')" href="/event/{slug}?hsLang=en">
    <div class="event-card-type"><p>{kind}</p></div></a>
  <div class="c-card-content"><h4><a href="/event/{slug}?hsLang=en">{title}</a></h4>
    <div class="event-display-date"><p><time datetime="2025-09-10T18:30:00-07:00">{label}</time></p></div>
    <div class="event-summary"><p>Summary of {title}.</p></div></div>
</div></div>'''


def _detail(location='<p>Museum of Tolerance<br><i>Hertz Theater</i></p>', price='<span>Included with Admission</span>'):
    return f'''<html><body>
<div class="event-location"><h4>Location</h4><div>{location}</div></div>
<div class="event-links"><a class="w-button" href="https://tickets.example">Get Tickets</a>{price}</div>
<div class="event-about"><p>Full description.</p></div></body></html>'''


def _run(cards, details=None):
    pages = {LISTING: '<html><body>' + ''.join(cards) + '</body></html>'}
    pages.update({f'{BASE}/event/{slug}': html for slug, html in (details or {}).items()})
    s = MuseumOfToleranceScraper()
    s.fetch_page = lambda url, retry=3: pages.get(url)
    s.prefetch_pages = lambda urls, max_concurrent=5: None
    return s.scrape()


@pytest.mark.unit
def test_parses_card_and_detail(mock_geocoding_service):
    when = _future(5)
    [e] = _run([_card('talk-one', 'Talk One', _label(when))], {'talk-one': _detail()})

    assert e.title == 'Talk One'
    assert e.event_date == when
    assert e.url == f'{BASE}/event/talk-one'  # language parameter dropped
    assert e.image_url == 'https://img.example/talk-one.jpg'
    assert e.description == 'Full description.'
    assert e.venue_name == 'Museum of Tolerance'
    assert (e.latitude, e.longitude) == (34.0539973, -118.4018041)
    assert e.price is None and not e.is_free and e.price_note == 'Included with admission'
    assert e.category == 'Education'
    assert e.region == 'westside'


@pytest.mark.unit
def test_screening_is_free_and_film(mock_geocoding_service):
    [e] = _run([_card('film', 'A Film', _label(_future(3)), kind='Screening')],
               {'film': _detail(price='<span>Free</span>')})

    assert e.is_free and e.category == 'Film'


@pytest.mark.unit
def test_stated_price_is_kept(mock_geocoding_service):
    [e] = _run([_card('gala', 'Gala', _label(_future(3)), kind='Special Event')],
               {'gala': _detail(price='<span>Tickets $25 - $40</span>')})

    assert e.price == 25.0 and e.price_note == 'Tickets $25 - $40'


@pytest.mark.unit
def test_past_year_with_matching_weekday_is_dropped(mock_geocoding_service):
    past = _future(-30)
    assert _run([_card('old', 'Old Talk', _label(past))], {'old': _detail()}) == []


@pytest.mark.unit
def test_year_typo_resolved_by_weekday(monkeypatch, mock_geocoding_service):
    """The live case: 'Sunday, December 20, 2025'. Dec 20 2025 was a Saturday and
    Dec 20 2026 is a Sunday, so the printed year is a typo and the date is 2026."""
    monkeypatch.setattr(mot, 'la_now', lambda: datetime(2026, 12, 2, 9, 0))
    scraper = MuseumOfToleranceScraper()

    assert scraper._parse_date('Sunday, December 20, 2025 • 12:00 PM', 'Anna Paikow') == datetime(2026, 12, 20, 12, 0)
    # A weekday that fits neither year is dropped, not guessed.
    assert scraper._parse_date('Monday, December 20, 2025 • 12:00 PM', 'X') is None
    # A future year whose weekday disagrees is a typo too: Dec 20 2027 is a
    # Monday, so "Sunday ... 2027" is Dec 20 2026, not a year late.
    assert scraper._parse_date('Sunday, December 20, 2027 • 12:00 PM', 'Y') == datetime(2026, 12, 20, 12, 0)
    # Whole card through the scraper.
    cards = [_card('anna', 'Anna Paikow', 'Sunday, December 20, 2025 • 12:00 PM')]
    [e] = _run(cards, {'anna': _detail()})
    assert e.event_date == datetime(2026, 12, 20, 12, 0)


@pytest.mark.unit
def test_closure_members_online_and_other_venue(mock_geocoding_service):
    cards = [
        _card('closed', 'Museum Closed for Holiday', _label(_future(2)), kind='Notice'),
        _card('members', 'Members Only Preview', _label(_future(3)), kind='Special Event'),
        _card('online', 'A Webinar', _label(_future(4)), kind='Speaker Series'),
        _card('elsewhere', 'Offsite Talk', _label(_future(5)), kind='Speaker Series'),
    ]
    details = {
        'online': _detail(location='<p>Online via Zoom</p>'),
        'elsewhere': _detail(location='<address>Santa Monica Public Library, 601 Santa Monica Blvd, Santa Monica, CA 90401</address>'),
    }

    events = _run(cards, details)

    assert [e.title for e in events] == ['Offsite Talk']
    assert events[0].venue_name.startswith('Santa Monica Public Library')
    assert events[0].latitude is not None  # geocoded, not the museum's pin


@pytest.mark.unit
def test_detail_failure_keeps_card(mock_geocoding_service):
    [e] = _run([_card('nodetail', 'No Detail', _label(_future(3)))])

    assert e.description == 'Summary of No Detail.' and e.price_note == ''


@pytest.mark.unit
def test_unrecognised_page_yields_nothing(mock_geocoding_service):
    assert _run([]) == []
    assert _run(['<div class="filter-card"><h4>No link</h4></div>']) == []
