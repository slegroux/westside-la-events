"""
Unit tests for the LA Plaza de Cultura y Artes scraper.

Offline: fetch_page returns hand-built program rows. Dates are relative to today.
"""
import pytest

from src.scrapers.la_plaza import LAPlazaScraper
from tests.unit.museum_helpers import future, long_date


def _item(slug, title, day, time='7:00 pm', venue='LA Cocina de Gloria Molina'):
    return (
        f'<li class="event-list-item"><div class="pull-right"><a class="btn" href="https://lapca.org/event/{slug}/">Details</a></div>'
        f'<a class="img-thumbnail"><img class="wp-post-image" src="data:image/gif;base64,AAAA" '
        f'data-src="https://lapca.org/wp-content/{slug}.jpg"></a>'
        f'<div><h3><a href="https://lapca.org/event/{slug}/?event_date={day:%Y-%m-%d}">{title}</a></h3>'
        f'<div class="meta-data alt"><div><a rel="tag">{venue}</a></div>'
        f'<div><i class="fa fa-calendar"></i> {long_date(day)}</div>'
        f'<div><i class="fa fa-clock-o"></i> {time}</div></div>'
        f'<p class="event-excerpt">Learn to cook.</p></div></li>'
    )


def _run(*items):
    scraper = LAPlazaScraper()
    scraper.fetch_page = lambda url, retry=3: '<html><body><ul>' + ''.join(items) + '</ul></body></html>'
    return scraper.scrape()


@pytest.mark.unit
def test_paid_class_parse(mock_geocoding_service):
    day = future(9)
    (e,) = _run(_item('mole', 'Sabor a Mole | $65', day))
    assert e.title == 'Sabor a Mole'
    assert e.event_date == day.replace(hour=19)
    assert e.price == 65.0 and not e.is_free and e.price_note == ''
    assert e.url == f'https://lapca.org/event/mole/?event_date={day:%Y-%m-%d}'
    assert e.description == 'Learn to cook.'
    assert e.image_url == 'https://lapca.org/wp-content/mole.jpg'
    assert e.venue_name == 'LA Plaza de Cultura y Artes'
    assert e.region == 'beyond'


@pytest.mark.unit
def test_status_suffixes(mock_geocoding_service):
    sold, free, bare = _run(
        _item('sold', 'Tamales | SOLD OUT', future(4)),
        _item('free', 'Tour: Good Grief! | Free with RSVP', future(5), '12:00 pm'),
        _item('bare', 'Open Talk', future(6)),
    )
    assert sold.title == 'Tamales' and sold.price is None and sold.price_note == 'Sold out'
    assert free.title == 'Tour: Good Grief!' and free.is_free and free.price is None
    assert bare.title == 'Open Talk' and bare.price is None and not bare.is_free and bare.price_note == ''


@pytest.mark.unit
def test_past_and_undated_rows_are_dropped(mock_geocoding_service):
    undated = (
        '<li class="event-list-item"><h3><a href="https://lapca.org/event/x/">Mystery</a></h3>'
        '<div class="meta-data alt"><div>Somewhere</div></div></li>'
    )
    events = _run(_item('keep', 'Keep | $45', future(7)), _item('old', 'Old | $45', future(-3)), undated)
    assert [e.title for e in events] == ['Keep']


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    scraper = LAPlazaScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
    assert _run() == []
    scraper.fetch_page = lambda url, retry=3: '<html><body>Just a moment...</body></html>'
    assert scraper.scrape() == []
