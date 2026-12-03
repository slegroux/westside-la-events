"""
Offline test for the Electric Lodge scraper: a hand-built Wix events page of
text blocks. Dates are relative to today; the one weekday typo case is built by
giving a date the wrong weekday name.
"""
from datetime import date, datetime, timedelta

import pytest

from src.scrapers.electric_lodge import ElectricLodgeScraper
from src.scrapers import electric_lodge, theater_runs
from src.scrapers.theater_runs import now_la


def _block(n, lines, title, href):
    body = ''.join(f'<h3><span>{l}</span></h3>' for l in lines)
    return (f'<div id="blk{n}"><div data-testid="richTextElement">{body}</div>'
            f'<div data-testid="richTextElement"><h3><span>{title}</span></h3></div>'
            f'<a href="{href}">Learn More &amp; Reserve Tickets</a></div>')


def _day(days):
    d = now_la().date() + timedelta(days=days)
    return d, f"{d:%A}, {d:%B} {d.day}"


def _scrape(*blocks):
    scraper = ElectricLodgeScraper()
    scraper.fetch_page = lambda url, retry=3: f'<html><body>{"".join(blocks)}</body></html>'
    return scraper.scrape()


@pytest.mark.unit
def test_single_date_block_has_time_price_and_ticket_link():
    d, label = _day(6)
    events = _scrape(_block(1, [label, '8:00 PM', '$15 Tickets', 'A staff showcase.'],
                            'High Voltage', 'https://www.eventbrite.com/e/hv-1'))
    assert len(events) == 1
    e = events[0]
    assert e.title == 'High Voltage'
    assert (e.event_date.date(), e.event_date.hour) == (d, 20)
    assert e.price == 15.0 and e.description == 'A staff showcase.'
    assert e.url == f'https://www.eventbrite.com/e/hv-1#{d}T20:00'
    assert e.venue_name == 'Electric Lodge' and e.region == 'westside'


@pytest.mark.unit
def test_run_with_select_dates_is_one_event_spanning_the_run():
    s, _ = _day(10)
    e_, _ = _day(25)
    rng = f"{s:%B} {s.day} - {e_:%B} {e_.day}"
    events = _scrape(_block(1, [rng, '3:30 PM & 7:00 PM on Select Weekend Dates', '$48 - $78', 'Holiday ballet.'],
                            'KRAMPUS', 'https://www.simpletix.com/e/k'))
    assert len(events) == 1
    e = events[0]
    assert (e.event_date.date(), e.end_date.date()) == (s, e_)
    assert e.price is None and e.price_note == '$48–$78'
    assert 'Select Weekend Dates' in e.description
    assert e.url.endswith(f'#run-{s}')


@pytest.mark.unit
def test_weekday_that_disagrees_with_the_date_is_skipped():
    d, _ = _day(7)
    wrong = f"{(d + timedelta(days=1)):%A}, {d:%B} {d.day}"
    assert _scrape(_block(1, [wrong, '7:00 PM', '$30 Tickets'], 'Rock Bottom', 'https://e.test/rb')) == []


@pytest.mark.unit
def test_blood_drive_and_past_dates_dropped():
    _, label = _day(8)
    past_d = now_la().date() - timedelta(days=40)
    past = f"{past_d:%A}, {past_d:%B} {past_d.day}"
    events = _scrape(
        _block(1, [label, '11:00 AM - 5:00 PM', 'Free Reservation'], 'Red Cross Blood Drive', 'https://r.test/'),
        _block(2, [past, '8:00 PM'], 'Old Show', 'https://e.test/old'),
    )
    assert events == []


@pytest.mark.unit
def test_page_without_event_blocks_returns_empty():
    assert _scrape('<p>Coming soon</p>') == []


@pytest.mark.unit
def test_year_less_run_across_new_year_is_the_run_in_progress_not_next_december(monkeypatch):
    fixed = lambda: datetime(2027, 1, 2, 12, 0)
    monkeypatch.setattr(electric_lodge, 'now_la', fixed)
    monkeypatch.setattr(theater_runs, 'now_la', fixed)
    events = _scrape(_block(1, ['December 18 - January 3', 'on Select Weekend Dates'], 'KRAMPUS', 'https://tix.example/k'))
    assert len(events) == 1
    e = events[0]
    assert (e.event_date, e.end_date) == (datetime(2026, 12, 18), datetime(2027, 1, 3))
    assert e.url == 'https://tix.example/k#run-2026-12-18'
