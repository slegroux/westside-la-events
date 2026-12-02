"""Unit tests for the Permanent Records Roadhouse scraper (static table, offline)."""
from datetime import timedelta

import pytest

from src.scrapers.permanent_records_roadhouse import PermanentRecordsRoadhouseScraper
from src.scrapers.yearless import la_now


def _day(days):
    return (la_now() + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


def _ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _row(when, time_text, lines, price='', link='', img='images/x.jpg', weekday=None):
    day_name = weekday or when.strftime('%A')
    date_text = f"{day_name}, {when.strftime('%B')} {_ordinal(when.day)}" + (f" - {time_text}" if time_text else '')
    anchor = f'<a href="{link}" target="_NEW"><i>Buy tickets!</i></a>' if link else ''
    return f'''<tr>
      <td width="25%"><center><b><img height="150" src="{img}" width="150"></b></center></td>
      <td width="50%"><font><b><i>{date_text}</i><BR><BR>{"<BR>".join(lines)}</b></font></td>
      <td width="25%"><center><b>{price}<BR><BR>{anchor}</b></center></td>
    </tr>'''


def _run(rows):
    scraper = PermanentRecordsRoadhouseScraper()
    html = f'<html><body><table><tbody>{"".join(rows)}</tbody></table></body></html>'
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


@pytest.mark.unit
def test_parses_show_with_price_range_and_ticket_link(mock_geocoding_service):
    when = _day(4)
    events = _run([_row(when, '9:30', ['Babe Ruthless', 'Bed Bug Guru', 'Ultrabed'],
                        price='$10 ADVANCE<BR>$15 DOS', link='https://app.opendate.io/e/babe')])
    assert len(events) == 1
    e = events[0]
    assert e.title == 'Babe Ruthless'
    # "9:30" has no am/pm: a nightclub listing is read as evening.
    assert e.event_date == when.replace(hour=21, minute=30) and e.event_date.tzinfo is None
    assert e.description == 'With Bed Bug Guru, Ultrabed. Doors 9:30 PM'
    assert e.url == 'https://app.opendate.io/e/babe'
    assert e.image_url == 'http://roadhouse.permanentrecordsla.com/images/x.jpg'
    assert e.price == 10.0 and e.price_note == '$10–$15' and not e.is_free
    assert e.category == 'Music' and e.region == 'beyond'


@pytest.mark.unit
def test_single_price_free_and_unknown_price(mock_geocoding_service):
    events = _run([
        _row(_day(2), '9PM', ['Single Price'], price='$10', link='https://x.example/a'),
        _row(_day(3), '12-8PM', ['Free Day Show'], price='FREE', link='https://x.example/b'),
        _row(_day(4), '7PM', ['Unknown Price'], link='https://x.example/c'),
    ])
    single, free, unknown = events
    assert single.price == 10.0 and single.price_note == ''
    assert free.is_free and free.price is None
    assert (free.event_date.hour, free.end_date) == (12, None)  # range end is not stored
    assert unknown.price is None and unknown.price_note == '' and not unknown.is_free


@pytest.mark.unit
def test_rows_without_link_get_unique_fragment_urls_and_category(mock_geocoding_service):
    when = _day(3)
    events = _run([
        _row(when, '6PM', ['Music Trivia'], price='$5 PER<BR>PLAYER'),
        _row(when, '6PM', ['Cupid Comedy']),
    ])
    assert [e.category for e in events] == ['Community', 'Comedy']
    assert events[0].url != events[1].url
    assert all(e.url.startswith('http://roadhouse.permanentrecordsla.com/#') for e in events)


@pytest.mark.unit
def test_skips_rows_without_time_past_dates_and_weekday_typos(mock_geocoding_service):
    when = _day(5)
    wrong_day = 'Monday' if when.strftime('%A') != 'Monday' else 'Tuesday'
    events = _run([
        _row(when, '', ['Record Store open 12-6pm;', 'bar & venue closed for a private event.']),
        _row(_day(-5), '9PM', ['Already Happened']),
        _row(when, '9PM', ['Typo Show'], weekday=wrong_day),
        _row(_day(2), '8PM', ['Good Show']),
    ])
    assert [e.title for e in events] == ['Good Show']


@pytest.mark.unit
def test_skips_placeholder_rows_and_survives_late_night_ranges(mock_geocoding_service):
    events = _run([
        _row(_day(3), '6PM', ['Details coming soon...']),
        _row(_day(4), '8PM', ['TBA']),
        _row(_day(5), '10-2am', ['Late Show']),
        _row(_day(6), '8PM', ['Good Show']),
    ])
    assert [e.title for e in events] == ['Late Show', 'Good Show']
    assert events[0].event_date.hour == 22  # "10-2am" starts at 10 pm


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    scraper = PermanentRecordsRoadhouseScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
    assert _run([]) == []
