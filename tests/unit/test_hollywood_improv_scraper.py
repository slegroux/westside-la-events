"""
Unit tests for the Hollywood Improv scraper.

Fully offline: fetch_page is replaced with a hand-built copy of the calendar
markup (a.item.wtimes). Dates are generated relative to today; the page
carries no year, so these also exercise the weekday-anchored year resolution.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.hollywood_improv import HollywoodImprovScraper


def _item(when, title='Joey Avery', href=None, item_id=14213134, room='The Main Room',
          status='Buy Now', time_text=None):
    href = href or f'/hollywood/event/{title.lower().replace(" ", "+")}/{item_id}/'
    time_text = time_text if time_text is not None else when.strftime('%I:%M%p').lstrip('0').lower()
    times = f'<div class="times"><span>{time_text}</span></div>' if time_text else ''
    return (
        f'<a class="item wtimes hasclubline" href="{href}" id="ev{item_id}">'
        f'<div class="dates"><div class="maindate"><dl><dt>{when:%b}</dt>'
        f'<dd>{when.day}<i>{when:%a}</i></dd></dl></div></div>'
        f'<div class="img bgimage" data-src="https://img.example/{item_id}.jpg"></div>'
        f'<div class="info"><h3>{title}</h3><div class="meta">{times}'
        f'<div class="city">@ {room}</div>'
        f'<span class="status">{status}</span></div></div></a>'
    )


def _run(items):
    scraper = HollywoodImprovScraper()
    scraper.fetch_page = lambda url, retry=3: f'<html><body>{"".join(items)}</body></html>'
    return scraper.scrape()


def _future(days, hour=19, minute=30):
    d = datetime.now() + timedelta(days=days)
    return d.replace(hour=hour, minute=minute, second=0, microsecond=0)


@pytest.mark.unit
def test_parses_show(mock_geocoding_service):
    when = _future(20)
    events = _run([_item(when)])

    assert len(events) == 1
    e = events[0]
    assert e.title == 'Joey Avery'
    assert e.event_date == when
    assert e.category == 'Comedy'
    assert e.venue_name == 'Hollywood Improv'
    assert e.url == 'https://improv.com/hollywood/event/joey+avery/14213134/'
    assert e.image_url == 'https://img.example/14213134.jpg'
    assert 'The Main Room' in e.description
    assert e.price is None and e.price_note == ''
    assert e.region == 'westside'


@pytest.mark.unit
def test_year_is_inferred_across_new_year(mock_geocoding_service):
    when = _future(200)  # the page shows only "Mon 14 Jun"-style text
    events = _run([_item(when)])
    assert [e.event_date for e in events] == [when]


@pytest.mark.unit
def test_wait_list_is_sold_out(mock_geocoding_service):
    events = _run([_item(_future(5), status='Wait List')])
    assert events[0].price is None
    assert events[0].price_note == 'Sold out'


@pytest.mark.unit
def test_drops_past_show(mock_geocoding_service):
    yesterday = datetime.now() - timedelta(days=1)
    assert _run([_item(yesterday.replace(hour=1, minute=0))]) == []


@pytest.mark.unit
def test_comic_page_links_stay_distinct(mock_geocoding_service):
    """Shows listed under one comedian page share a link; ids keep them apart."""
    items = [
        _item(_future(3), title='Martin Amini', href='/hollywood/comic/martin+amini/', item_id=111),
        _item(_future(4), title='Martin Amini', href='/hollywood/comic/martin+amini/', item_id=222),
    ]
    events = _run(items)
    assert len(events) == 2
    assert len({e.url for e in events}) == 2
    assert events[0].url == 'https://improv.com/hollywood/comic/martin+amini/#ev111'


@pytest.mark.unit
def test_item_without_time_is_skipped(mock_geocoding_service):
    assert _run([_item(_future(5), time_text='')]) == []


@pytest.mark.unit
def test_empty_or_unrecognised_page(mock_geocoding_service):
    assert _run([]) == []
    scraper = HollywoodImprovScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
