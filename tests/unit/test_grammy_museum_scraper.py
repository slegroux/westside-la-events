"""
Unit tests for the GRAMMY Museum scraper.

Offline: fetch_page returns hand-built program rows. Dates are relative to today.
"""
import pytest

from src.scrapers.grammy_museum import GrammyMuseumScraper
from tests.unit.museum_helpers import future


def _row(slug, title, day, times='(07:30 PM - 09:00 PM PT)', location='L.A.', sold_out=False):
    badge = '<div class="eventImgSoldOutContainer">Sold Out</div>' if sold_out else ''
    return (
        f'<div class="eventListItem"><div class="eventContent">'
        f'<div class="eventDate">{day:%B %d, %Y} {times}</div>'
        f'<div class="eventTitle"><a href="/event/{slug}">{title}</a></div>'
        f'<div class="eventLocationContainer"><div class="eventLocation">{location}</div></div></div>'
        f'<div class="eventImg" style="background-image:url(https://img.example/{slug}.jpg)">{badge}</div></div>'
    )


def _run(*rows):
    scraper = GrammyMuseumScraper()
    scraper.fetch_page = lambda url, retry=3: (
        '<html><body><div class="eventList">' + ''.join(rows) + '</div></body></html>'
    )
    return scraper.scrape()


@pytest.mark.unit
def test_la_program_parse(mock_geocoding_service):
    day = future(8)
    (e,) = _run(_row('spotlight-wale', 'Spotlight: Wale', day))
    assert e.title == 'Spotlight: Wale'
    assert e.event_date == day.replace(hour=19, minute=30)
    assert e.end_date == day.replace(hour=21)
    assert e.url == 'https://www.grammymuseum.org/event/spotlight-wale'
    assert e.image_url == 'https://img.example/spotlight-wale.jpg'
    assert e.category == 'Music'
    assert e.price is None and e.price_note == '' and not e.is_free
    assert e.region == 'beyond'


@pytest.mark.unit
def test_new_york_past_and_undated_rows_are_dropped(mock_geocoding_service):
    events = _run(
        _row('la', 'LA Show', future(5)),
        _row('nyc', 'New York Evening', future(6), '(07:30 PM - 09:00 PM ET)', 'N.Y.C.'),
        _row('old', 'Old Show', future(-2)),
    ) + _run(
        '<div class="eventListItem"><div class="eventContent"><div class="eventDate">TBA</div>'
        '<div class="eventTitle"><a href="/event/tba">TBA</a></div>'
        '<div class="eventLocation">L.A.</div></div></div>'
    )
    assert [e.title for e in events] == ['LA Show']


@pytest.mark.unit
def test_sold_out_replaces_price_with_a_note(mock_geocoding_service):
    (e,) = _run(_row('rosalia', 'A Conversation with ROSALIA', future(4), sold_out=True))
    assert e.price is None and not e.is_free and e.price_note == 'Sold out'


@pytest.mark.unit
def test_morning_program_time(mock_geocoding_service):
    day = future(12)
    (e,) = _run(_row('sensory', 'Sensory Friendly Saturdays', day, '(10:00 AM - 11:00 AM PT)'))
    assert e.event_date == day.replace(hour=10) and e.end_date == day.replace(hour=11)


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    scraper = GrammyMuseumScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
    assert _run() == []
    scraper.fetch_page = lambda url, retry=3: '<html><body>Forbidden</body></html>'
    assert scraper.scrape() == []
