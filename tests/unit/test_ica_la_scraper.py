"""
Unit tests for the ICA LA scraper.

Offline: fetch_page is replaced with a small copy of the calendar markup
(month blocks of `.calendar-event` cards). Dates are relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.ica_la import ICALAScraper


def _card(day, title, time='7 PM', href='/en/events/1-x', badges=('Public Programs',)):
    badge_html = ''.join(
        f'<div class="badge"><a class="blank-link" href="/en/calendar?category=1">{b}</a></div>'
        for b in badges)
    return f'''
<div class="calendar-event calendar-event--single-day col-sm-3">
  <div class="calendar-event__date-area"><div class="row">
    <div class="col-sm-6"><div class="calendar-event__weekday"><div>Thursday</div></div>
      <div class="calendar-event__day font-din--large">
            {day.day:02d}
      </div></div>
    <div class="col-sm-6"><div class="calendar-event__time">
              {time}
        </div></div>
  </div></div>
  <h3 class="calendar-event__title font-din--small">
    <a class="blank-link" href="{href}"><p>{title}</p></a>
  </h3>
  <div class="badges">{badge_html}</div>
  <div class="calendar-event__image blank-link"><a href="{href}">
    <img srcset="https://cdn.example/img.jpg?w=408, https://cdn.example/img.jpg?w=816 2x"></a></div>
</div>'''


def _page(*cards):
    """cards: (date, card html); grouped into month blocks in the order given."""
    months = {}
    for day, html in cards:
        months.setdefault((day.year, day.month), (f'{day:%B}', []))[1].append(html)
    blocks = ''.join(
        f'<div class="calendar__month "><h2 class="calendar__month-name title outlined">{name}</h2>'
        f'<div class="row">{"".join(items)}</div></div>'
        for name, items in months.values())
    return f'<html><body>{blocks}</body></html>'


def _run(html):
    scraper = ICALAScraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


def _soon(days=10):
    return datetime.now().date() + timedelta(days=days)


@pytest.mark.unit
def test_parses_timed_event_and_region(mock_geocoding_service):
    day = _soon()
    events = _run(_page((day, _card(day, 'Catalogue Launch: <em>Speaking in Tongues</em>',
                                    time='7 PM - 8:30 PM', href='/es/events/3937-launch'))))
    assert len(events) == 1
    e = events[0]
    assert e.title == 'Catalogue Launch: Speaking in Tongues'
    assert e.event_date == datetime(day.year, day.month, day.day, 19, 0)
    assert e.end_date == datetime(day.year, day.month, day.day, 20, 30)
    assert e.url == 'https://www.theicala.org/en/events/3937-launch'
    assert e.image_url == 'https://cdn.example/img.jpg?w=408'
    assert e.category == 'Art' and e.region == 'beyond'
    assert e.venue_name == 'Institute of Contemporary Art, Los Angeles'
    assert e.price_note == '' and not e.is_free
    assert 'Public Programs' in e.description


@pytest.mark.unit
def test_single_time_and_morning(mock_geocoding_service):
    day = _soon(3)
    (e,) = _run(_page((day, _card(day, 'Family Day', time='11 AM'))))
    assert e.event_date.hour == 11 and e.end_date is None


@pytest.mark.unit
def test_series_gets_fragment_urls_and_offsite_is_dropped(mock_geocoding_service):
    d1, d2 = _soon(4), _soon(5)
    html = _page(
        (d1, _card(d1, 'Tour', href='/en/events/7-tour')),
        (d2, _card(d2, 'Tour', href='/en/events/7-tour')),
        (d2, _card(d2, 'Elsewhere', href='/en/events/8-away', badges=('Public Programs', 'Offsite'))),
    )
    events = _run(html)
    assert [e.url for e in events] == [
        f'https://www.theicala.org/en/events/7-tour#{d1:%Y-%m-%d}',
        f'https://www.theicala.org/en/events/7-tour#{d2:%Y-%m-%d}',
    ]


@pytest.mark.unit
def test_yearless_past_and_far_dates_are_rejected(mock_geocoding_service):
    old = _soon(-20)   # next occurrence is ~11 months away: a misread, not an event
    yesterday = _soon(-1)
    html = _page((old, _card(old, 'Long Gone')), (yesterday, _card(yesterday, 'Yesterday Show')))
    # Yesterday's card resolves to yesterday (not next year), and is then dropped as past.
    assert [e.title for e in _run(html)] == []


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    assert _run('<html><body>Maintenance</body></html>') == []
    assert _run(None) == []
