"""
Unit tests for The Crow scraper.

Fully offline: _render_widget (the Playwright step) is replaced with a
hand-built copy of the eventscalendar.co card markup read from the widget's
shadow root. Dates are generated relative to today.
"""
from datetime import date, datetime, time, timedelta

import pytest

from src.scrapers.the_crow import TheCrowScraper

ZWSP = '​'


def _card(title, date_text, times=('8:00pm', '9:30pm'), href='https://www.eventbrite.com/e/x-1',
          desc='A funny night.'):
    time_html = ''
    if times:
        time_html = (
            '<div class="cl-event__field cl-event__field--time"><span class="cl-event__field__value">'
            + f'<span>{times[0]}</span><span>-</span><span>{times[1]}</span></span></div>'
        )
    link = f'<a href="{href}" target="_blank">{title}</a>' if href else title
    return (
        '<div class="cl-card cl-event-card cl-event-card--vertical"><div class="cl-card__content">'
        '<div class="cl-event-card__cover"><div class="cl-image__img" '
        'style="padding-bottom: 50%; background-image: url(&quot;https://img.example/x.jpg?a=1&amp;b=2&quot;);"></div></div>'
        f'<div class="cl-event-card__title"><span>{link}</span></div>'
        '<div class="cl-event-card__details">'
        f'<div class="cl-event__field cl-event__field--date"><span class="cl-event__field__value">{ZWSP}{date_text}</span></div>'
        f'{time_html}'
        '<div class="cl-event__field cl-event__field--location"><span class="cl-event__field__value">The Crow</span></div>'
        '</div>'
        f'<div class="cl-event-card__description__text">{desc}</div>'
        '</div></div>'
    )


def _fmt(d):
    return f"{d.strftime('%A')}, {d.strftime('%B')} {d.day}, {d.year}"


def _run(cards_html):
    scraper = TheCrowScraper()
    scraper._render_widget = lambda: cards_html
    return scraper.scrape()


def _day(offset):
    return date.today() + timedelta(days=offset)


@pytest.mark.unit
def test_single_show_parsed(mock_geocoding_service):
    d = _day(10)
    events = _run(_card('Where\'s My Son', _fmt(d), ('8:00pm', '9:30pm'),
                        href='https://www.eventbrite.com/e/wheres-my-son-1'))

    assert len(events) == 1
    e = events[0]
    assert e.title == "Where's My Son"
    assert e.event_date == datetime.combine(d, time(20, 0))
    assert e.end_date == datetime.combine(d, time(21, 30))
    assert e.url == 'https://www.eventbrite.com/e/wheres-my-son-1'
    assert e.category == 'Comedy'
    assert e.description == 'A funny night.'
    assert e.image_url == 'https://img.example/x.jpg?a=1&b=2'
    assert e.venue_name == 'The Crow (Bergamot Station F4)'
    assert e.region == 'westside'
    assert (e.latitude, e.longitude) == (TheCrowScraper.VENUE_LAT, TheCrowScraper.VENUE_LNG)
    # Price is not in the widget: unknown stays empty.
    assert e.price is None and not e.is_free and e.price_note == ''


@pytest.mark.unit
def test_past_events_dropped(mock_geocoding_service):
    html = _card('Old Show', _fmt(_day(-3))) + _card('New Show', _fmt(_day(3)))
    events = _run(html)
    assert [e.title for e in events] == ['New Show']


@pytest.mark.unit
def test_shared_url_gets_unique_fragments(mock_geocoding_service):
    shared = 'https://www.eventbrite.com/e/live-at-the-crow-1'
    a, b = _day(5), _day(6)
    html = (_card('Live at the Crow', _fmt(a), href=shared)
            + _card('Live at the Crow', _fmt(b), href=shared)
            + _card('Solo', _fmt(a), href='https://www.eventbrite.com/e/solo-2'))
    events = _run(html)
    urls = {e.title + e.event_date.isoformat(): e.url for e in events}
    live = [e.url for e in events if e.title == 'Live at the Crow']
    assert len(set(live)) == 2
    assert live[0] == f"{shared}#{a.isoformat()}T20:00"
    assert live[1] == f"{shared}#{b.isoformat()}T20:00"
    assert 'https://www.eventbrite.com/e/solo-2' in urls.values()


@pytest.mark.unit
def test_duplicate_card_collapsed(mock_geocoding_service):
    d = _day(4)
    events = _run(_card('Same', _fmt(d)) + _card('Same', _fmt(d)))
    assert len(events) == 1


@pytest.mark.unit
def test_date_range_uses_first_session_and_notes_run(mock_geocoding_service):
    first = _day(20)
    last = first + timedelta(days=70)
    text = f"{first.strftime('%a')}, {first.strftime('%b')} {first.day} - {last.strftime('%a')}, {last.strftime('%b')} {last.day}, {last.year}"
    events = _run(_card('Stand Up 1 Classes', text, ('7:00pm', '10:00pm')))

    assert len(events) == 1
    e = events[0]
    assert e.event_date == datetime.combine(first, time(19, 0))
    assert e.end_date is None
    assert e.description.endswith(f'Runs {text}.')


@pytest.mark.unit
def test_range_start_year_rolls_back_across_new_year(mock_geocoding_service):
    # "Mon, Dec 28 - Mon, Jan 11, <next year>": the start belongs to the year before the end.
    d1, d2 = TheCrowScraper._parse_days('Mon, Dec 28 - Mon, Jan 11, 2027')
    assert d1 == date(2026, 12, 28) and d2 == date(2027, 1, 11)
    d1, d2 = TheCrowScraper._parse_days('Mon, Jan 11 - Mon, Mar 15, 2027')
    assert d1 == date(2027, 1, 11) and d2 == date(2027, 3, 15)


@pytest.mark.unit
@pytest.mark.parametrize('text', [
    'Mon, Jan 11 - Mon, Mar 15',   # range without any year
    'Monday, January 11',          # single day without a year
    'Someday soon',
    'Tuesday, Smarch 5, 2027',     # unknown month
    '',
])
def test_undated_or_unparseable_days_rejected(text):
    assert TheCrowScraper._parse_days(text) == (None, None)


@pytest.mark.unit
def test_unparseable_date_card_skipped(mock_geocoding_service):
    html = _card('Mystery', 'Sometime in spring') + _card('Real', _fmt(_day(2)))
    assert [e.title for e in _run(html)] == ['Real']


@pytest.mark.unit
def test_missing_time_is_midnight_without_end(mock_geocoding_service):
    d = _day(7)
    events = _run(_card('Open Day', _fmt(d), times=None))
    assert len(events) == 1
    assert events[0].event_date == datetime.combine(d, time(0, 0))
    assert events[0].end_date is None


@pytest.mark.unit
def test_midnight_crossing_end_time_rolls_to_next_day(mock_geocoding_service):
    d = _day(7)
    events = _run(_card('Late Show', _fmt(d), ('11:00pm', '12:30am')))
    assert events[0].end_date == datetime.combine(d + timedelta(days=1), time(0, 30))


@pytest.mark.unit
def test_card_without_link_falls_back_to_events_page(mock_geocoding_service):
    events = _run(_card('No Link', _fmt(_day(3)), href=None))
    assert events[0].url == TheCrowScraper.EVENTS_URL


@pytest.mark.unit
@pytest.mark.parametrize('html', ['', '<div class="cl-header">Upcoming</div>'])
def test_empty_or_unrecognised_widget_returns_nothing(html):
    assert _run(html) == []


@pytest.mark.unit
def test_render_failure_returns_nothing(mock_geocoding_service):
    scraper = TheCrowScraper()
    scraper._render_widget = lambda: ''
    assert scraper.scrape() == []
