"""Unit tests for the 1720 scraper (Rockhouse cards, offline)."""
from datetime import timedelta

import pytest

from src.scrapers.rockhouse_1720 import Rockhouse1720Scraper
from src.scrapers.yearless import la_now


def _day(days):
    return (la_now() + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


def _card(slug, title, when, time_text='9 pm', sub='', cta='on-sale'):
    date_text = f"{when.strftime('%a')}, {when.strftime('%b')} {when.day:02d}"  # "Fri, Dec 04"
    time_html = (f'<div class="eventsColor eventDoorStartDate d-flex"><span class="font0by75">{time_text}</span></div>'
                 if time_text else '')
    return f'''
    <div class="col-12 eventWrapper rhpSingleEvent rhp-event__single-event--grid">
      <div class="rhp-event-thumb">
        <a class="url" href="https://1720.la/event/{slug}/1720/los-angeles-california/" title="{title}">
          <div class="rhp-events-event-image"><img src="https://img.example/{slug}.jpg"></div></a>
      </div>
      <div class="eventDateList"><div id="eventDate" class="mb-0 eventMonth singleEventDate text-uppercase">{date_text}</div></div>
      <a id="eventTitle" class="url" href="https://1720.la/event/{slug}/1720/los-angeles-california/">
        <h2 class="rhp-event__title--grid">{title}</h2></a>
      <h4 id="evSubHead" class="eventSubHeader">{sub}</h4>
      <div class="eventAgeRestriction">Ages 18 and up</div>
      <div class="rhpEventDetails">{time_html}</div>
      <span class="col-12 rhp-event-cta {cta}"><a class="btn" href="https://www.etix.com/x">Buy Tickets</a></span>
    </div>'''


def _run(cards):
    scraper = Rockhouse1720Scraper()
    html = f'<html><body><div class="row">{"".join(cards)}</div></body></html>'
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


@pytest.mark.unit
def test_parses_card_date_and_door_time(mock_geocoding_service):
    when = _day(5)
    events = _run([_card('space-wizard', 'Hostile : Space Wizard', when, '9 pm', sub='Hydraulix, Digitist')])
    assert len(events) == 1
    e = events[0]
    assert e.title == 'Hostile : Space Wizard'
    assert e.event_date == when.replace(hour=21) and e.event_date.tzinfo is None
    assert e.description == 'Hydraulix, Digitist. Doors 9 pm. Ages 18 and up'
    assert e.url == 'https://1720.la/event/space-wizard/1720/los-angeles-california/'
    assert e.image_url == 'https://img.example/space-wizard.jpg'
    assert e.category == 'Music' and e.price is None and not e.is_free
    assert e.region == 'beyond'  # Arts District, outside the Westside box


@pytest.mark.unit
def test_half_hour_time_and_status_classes(mock_geocoding_service):
    events = _run([
        _card('a', 'Evening Show', _day(2), '7:30 pm'),
        _card('b', 'Sold Show', _day(3), cta='sold-out'),
        _card('c', 'Free Show', _day(4), cta='free'),
        _card('d', 'Cancelled Show', _day(5), cta='canceled'),
    ])
    assert [e.title for e in events] == ['Evening Show', 'Sold Show', 'Free Show']
    assert (events[0].event_date.hour, events[0].event_date.minute) == (19, 30)
    assert events[1].price_note == 'Sold out' and events[1].price is None
    assert events[2].is_free and events[2].price_note == ''


@pytest.mark.unit
def test_skips_past_and_timeless_cards_and_dedupes(mock_geocoding_service):
    events = _run([
        _card('old', 'Old Show', _day(-5)),
        _card('nt', 'No Time', _day(4), time_text=''),
        _card('ok', 'Kept Show', _day(3)),
        _card('ok', 'Kept Show', _day(3)),
    ])
    assert [e.title for e in events] == ['Kept Show']


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    scraper = Rockhouse1720Scraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
    assert _run([]) == []
