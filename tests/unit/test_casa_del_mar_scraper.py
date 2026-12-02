"""
Unit tests for the Hotel Casa del Mar Lobby Lounge scraper.

Offline: fetch_page serves a trimmed copy of the lounge page's server-rendered
Live Entertainment calendar. Dates are relative to today in LA time and printed
the way the site does ("December 2, Wednesday"), with no year.
"""
from datetime import timedelta

import pytest

from src.scrapers.casa_del_mar import CasaDelMarScraper
from src.scrapers.yearless import la_now

URL = CasaDelMarScraper.EVENTS_URL


def _day(n):
    return (la_now() + timedelta(days=n)).date()


def _set(performer, start, end, bio='', img='https://img.example/p.png'):
    return f'''
<button class="calendar__info-item" data-calendar-title="">
  <span class="calendar__info-label"><span class="calendar__info-title">Evening</span>
  <span class="calendar__info-time"><span class="calendar__info-time-item">{start}</span>
    – <span class="calendar__info-time-item">{end}</span></span></span>
  <div class="calendar__info-value"><span>{performer}</span><span class="calendar__info-switch"></span></div>
</button>
<div class="performer performer--hidden" data-calendar-popup="">
  <div class="performer__photo-container"><img class="performer__photo" data-src="{img}" src="data:image/svg+xml,x"></div>
  <div class="performer__main"><p class="performer__title">{performer}</p>
  <p class="performer__description">{bio}</p></div>
</div>'''


def _daybox(day, *sets, weekday=None):
    label = f"{day:%B} {day.day}, {weekday or day.strftime('%A')}"
    return (f'<div class="calendar__list-item"><div class="calendar__date">{label}</div>'
            f'<div class="calendar__info">{"".join(sets)}</div></div>')


def _run(*days):
    scraper = CasaDelMarScraper()
    html = ('<html><body><div class="calendar__list swiper"><div class="swiper-wrapper">'
            f'<div class="swiper-slide">{"".join(days)}</div></div></div></body></html>')
    scraper.fetch_page = lambda url, retry=3: html if url == URL else None
    return scraper.scrape()


@pytest.mark.unit
def test_parses_performer_times_bio_and_image(mock_geocoding_service):
    d = _day(3)
    (e,) = _run(_daybox(d, _set('Alison Albrecht', '6:30 PM', '9:30 PM', bio='A soulful singer-songwriter.')))
    assert e.title == 'Alison Albrecht'
    assert (e.event_date.hour, e.event_date.minute) == (18, 30) and e.event_date.date() == d
    assert (e.end_date.hour, e.end_date.minute) == (21, 30)
    assert e.event_date.tzinfo is None
    assert e.description == ('Live music in the Lobby Lounge at Hotel Casa del Mar. '
                             'A soulful singer-songwriter.')
    assert e.image_url == 'https://img.example/p.png'
    assert e.url == f'{URL}#{e.event_date:%Y-%m-%dT%H:%M}'
    assert e.category == 'Music' and e.region == 'westside'
    assert e.price is None and e.price_note == '' and not e.is_free
    assert (e.latitude, e.longitude) == (CasaDelMarScraper.VENUE_LAT, CasaDelMarScraper.VENUE_LNG)


@pytest.mark.unit
def test_two_sets_on_one_day_get_distinct_urls(mock_geocoding_service):
    d = _day(4)
    events = _run(_daybox(d, _set('Early Act', '3:00 PM', '5:00 PM'), _set('Late Act', '7:30 PM', '10:30 PM')))
    assert [e.title for e in events] == ['Early Act', 'Late Act']
    assert events[0].url != events[1].url


@pytest.mark.unit
def test_past_set_wrong_weekday_and_missing_time_are_skipped(mock_geocoding_service):
    today = la_now().date()
    wrong = 'Monday' if _day(5).strftime('%A') != 'Monday' else 'Tuesday'
    events = _run(
        _daybox(_day(-1), _set('Yesterday', '6:30 PM', '9:30 PM')),
        _daybox(today, _set('Earlier Today', '12:01 AM', '12:02 AM')),
        _daybox(_day(5), _set('Typo Day', '6:30 PM', '9:30 PM'), weekday=wrong),
        _daybox(_day(6), _set('No Time', '', '')),
        _daybox(_day(7), _set('Kept', '7:30 PM', '10:30 PM')),
    )
    assert [e.title for e in events] == ['Kept']


@pytest.mark.unit
def test_empty_or_failed_page_returns_nothing(mock_geocoding_service):
    assert _run() == []
    scraper = CasaDelMarScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
