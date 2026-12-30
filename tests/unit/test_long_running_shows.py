"""Long museum shows and permanent exhibits stay listed for their whole run;
other listings stored as long spans stay hidden after 90 days."""
from datetime import datetime, timedelta

import pytest
from fasthtml.common import to_xml

from src.data.models import Event
from src.web.components import _date_chip, _event_json_ld, _format_event_date

TODAY = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)


def _event(title, category, start_days, end_days):
    return Event(title=title, category=category, source='Test', venue_name=f'{title} Hall',
                 url=f'https://example.com/{title}', event_date=TODAY + timedelta(days=start_days),
                 end_date=TODAY + timedelta(days=end_days))


@pytest.fixture
def stocked(db):
    for event in (
        _event('LongShow', 'Art', -200, 30),
        _event('GalleryShow', 'Art Shows & Galleries', -200, 30),
        _event('Collection', 'Art', -2000, 9000),
        _event('ClosedShow', 'Art', -200, -1),
        _event('FutureShow', 'Art', 20, 200),
        _event('WeeklyComedy', 'Comedy', -200, 30),
        _event('ShortRun', 'Theater', -20, 30),
    ):
        db.insert_event(event)
    return db


@pytest.mark.parametrize('date_filter', ['today', 'tomorrow'])
def test_only_art_outlasts_the_90_day_limit(stocked, date_filter):
    titles = {e.title for e in stocked.search_events(date_filter=date_filter)}
    assert titles == {'LongShow', 'GalleryShow', 'Collection', 'ShortRun'}


def test_filter_tallies_match_the_list(stocked):
    categories, _, _ = stocked.get_filter_tallies(date_filter='today')
    assert sum(categories.values()) == len(stocked.search_events(date_filter='today')) == 4


def test_permanent_exhibit_shows_no_placeholder_date(stocked):
    event = next(e for e in stocked.search_events(date_filter='today') if e.title == 'Collection')
    event.event_date = TODAY + timedelta(days=8900)  # as the Today view does, near the end date
    assert _format_event_date(event) == 'Permanent exhibit'
    chip = to_xml(_date_chip(event))
    assert 'PERMANENT' in chip and 'href' not in chip
    assert 'endDate' not in str(_event_json_ld(event))


def test_relisted_show_appears_once(db):
    for start in (-300, -170):
        event = _event('Ponyo', 'Art', start, 14)
        event.title += ' | Academy Museum' if start == -300 else ''
        db.insert_event(event)
    assert [e.title for e in db.search_events(date_filter='today')] == ['Ponyo']


def test_permanent_exhibit_is_retired_when_its_source_drops_it(stocked):
    kept = {e.id for e in stocked.get_all_events() if e.title != 'Collection'}
    assert stocked.prune_stale_events('Test', kept) == 1
    assert 'Collection' not in {e.title for e in stocked.search_events(date_filter='today')}
    # An ordinary long show that has opened is still left alone.
    assert stocked.prune_stale_events('Test', set()) == 1  # FutureShow only


def test_on_view_lists_open_exhibitions_closing_soonest_and_permanent_last(stocked):
    stocked.insert_event(_event('ClosingSoon', 'Art', -10, 3))
    titles = [e.title for e in stocked.search_events(date_filter='today', exhibitions='open')]
    assert titles == ['ClosingSoon', 'GalleryShow', 'LongShow', 'Collection']


def test_on_view_tallies_match_the_list(stocked):
    for mode in ('open', 'moments'):
        categories, _, _ = stocked.get_filter_tallies(date_filter='today', exhibitions=mode)
        assert sum(categories.values()) == len(stocked.search_events(date_filter='today', exhibitions=mode)) > 0


@pytest.mark.parametrize('times, shown', [
    (['morning'], {'LongShow', 'GalleryShow', 'Collection'}),
    (['afternoon'], {'LongShow', 'GalleryShow', 'Collection'}),
    (['evening'], set()),
    (['night'], set()),
])
def test_timeless_exhibitions_count_as_daytime(stocked, times, shown):
    # ShortRun (a timeless Theater run) still matches no time of day.
    titles = {e.title for e in stocked.search_events(date_filter='today', times_of_day=times)}
    assert titles == shown


def test_timed_events_still_match_by_their_hour(stocked):
    evening = _event('Opening', 'Art', 0, 0)
    evening.event_date = TODAY.replace(hour=18)
    evening.end_date = None
    stocked.insert_event(evening)
    assert {e.title for e in stocked.search_events(date_filter='today', times_of_day=['evening'])} == {'Opening'}


# The page: dated events on one side of the switch, exhibitions on the other.

@pytest.fixture
def web(stocked, monkeypatch):
    from src.search.query import EventSearch
    from src.web import services
    for event in (
        _event('ClosingSoon', 'Art', -40, 3),
        _event('OpensToday', 'Art', 0, 60),
        _event('NewPermanent', 'Art', 0, 9000),
        Event(title='Talk', category='Art', source='Test', venue_name='Talk Hall',
              url='https://example.com/talk', event_date=TODAY.replace(hour=14)),
        Event(title='Gig', category='Music', source='Test', venue_name='Gig Hall',
              url='https://example.com/gig', event_date=TODAY.replace(hour=20)),
    ):
        stocked.insert_event(event)
    monkeypatch.setattr(services.state, 'db', stocked)
    monkeypatch.setattr(services.state, 'search', EventSearch(stocked))
    return services


def _titles(results):
    return [e.title for e in results.events]


def test_today_lists_events_openings_and_last_weeks_only(web):
    results = web._fetch_results(date_filter='today')
    titles = _titles(results)
    assert titles[-1] == 'ClosingSoon'  # after the day's events
    assert set(titles) == {'OpensToday', 'ShortRun', 'Talk', 'Gig', 'ClosingSoon'}
    assert (results.event_count, results.exhibition_count) == (5, 6)


@pytest.mark.parametrize('date_filter', ['today', 'on_view'])  # on_view: old links
def test_exhibitions_side_lists_every_open_show(web, date_filter):
    results = web._fetch_results('exhibitions', date_filter)
    assert _titles(results) == ['ClosingSoon', 'GalleryShow', 'LongShow', 'OpensToday', 'Collection', 'NewPermanent']
    assert results.show == 'exhibitions' and results.exhibition_count == 6


def test_evening_has_no_exhibitions(web):
    results = web._fetch_results('exhibitions', 'today', ['evening', 'night'])
    assert results.show == 'events' and _titles(results) == ['Gig'] and results.exhibition_count == 0


def test_long_shows_cannot_push_events_past_the_limit(web, stocked):
    for i in range(120):
        stocked.insert_event(_event(f'Show{i}', 'Art', -30 - i, 40 + i))
    results = web._fetch_results(date_filter='today')
    assert {'Talk', 'Gig'} <= set(_titles(results)) and results.event_count == 5
    assert results.exhibition_count == len(web._fetch_results('exhibitions', 'today').events) == 126


def test_counts_go_past_the_card_limit(web):
    for show in ('events', 'exhibitions'):
        assert web._fetch_results(show, 'today', limit=2).event_count == 5
    assert len(web._fetch_results(date_filter='today', limit=2).events) == 2


@pytest.mark.parametrize('date_filter', ['upcoming', 'tomorrow', 'this_week', 'this_weekend', 'this_month'])
def test_every_date_view_has_the_open_exhibitions(web, date_filter):
    assert {'GalleryShow', 'LongShow', 'Collection'} <= set(_titles(web._fetch_results('exhibitions', date_filter)))


def test_specific_date_uses_that_day(web):
    day = (TODAY + timedelta(days=25)).strftime('%Y-%m-%d')
    # On day 25 the two shows ending on day 30 are in their last week.
    assert set(_titles(web._fetch_results(date_filter='specific_date', specific_date=day))) == {'GalleryShow', 'LongShow'}
    assert _titles(web._fetch_results('exhibitions', 'specific_date', specific_date=day)) == [
        'GalleryShow', 'LongShow', 'OpensToday', 'FutureShow', 'Collection', 'NewPermanent']


def test_closing_show_is_listed_under_its_closing_day(web):
    show = next(e for e in web._fetch_events() if e.title == 'ClosingSoon')
    assert show.listed_on.date() == show.end_date.date()
    assert show.event_date.date() == (TODAY - timedelta(days=40)).date()
    assert 'CLOSES' in to_xml(_date_chip(show))


def test_switch_shows_both_totals_and_the_active_side(web):
    from src.web.components import results_switch
    html = to_xml(results_switch(web._fetch_results('exhibitions', 'this_weekend')))
    assert 'value="exhibitions"' in html and 'Open this weekend' in html
    assert html.index('Events') < html.index('Exhibitions') and html.count('aria-pressed="true"') == 1


@pytest.mark.parametrize('filters', [{'time_of_day': ['evening']}, {'category': ['Music']}])
def test_no_switch_without_exhibitions(web, filters):
    from src.web.components import results_switch
    html = to_xml(results_switch(web._fetch_results(date_filter='today', **filters)))
    assert '1 event<' in html and '<button' not in html and 'value="events"' in html


def test_exhibitions_separate_the_permanent_ones(web):
    from src.web.components import events_list
    results = web._fetch_results('exhibitions', 'today')
    html = to_xml(events_list(results.events, show=results.show))
    order = [html.index(x) for x in ('Temporary exhibitions', 'LongShow', 'Permanent exhibitions', 'Collection')]
    assert order == sorted(order)


def test_date_chip_names_a_far_closing_year():
    far, near = _event('Far', 'Art', -10, 700), _event('Near', 'Art', -10, 60)
    assert str(far.end_date.year) in to_xml(_date_chip(far))
    assert str(near.end_date.year) not in to_xml(_date_chip(near)).split('title=')[0].split('</span>')[1]


@pytest.mark.parametrize('today, first, last', [
    ('2026-12-28', '2027-01-02', '2027-01-03'),  # Monday
    ('2026-12-29', '2027-01-02', '2027-01-03'),
    ('2026-12-30', '2027-01-02', '2027-01-03'),
    ('2026-12-31', '2027-01-02', '2027-01-03'),
    ('2027-01-01', '2027-01-02', '2027-01-03'),
    ('2027-01-02', '2027-01-02', '2027-01-03'),  # Saturday
    ('2027-01-03', '2027-01-03', '2027-01-03'),  # Sunday: what is left of it
    ('2027-01-04', '2027-01-09', '2027-01-10'),
])
def test_this_week_and_weekend_end_on_the_coming_sunday(today, first, last):
    import sqlite3
    from src.data.database import Database
    conn = sqlite3.connect(':memory:')
    conn.execute('CREATE TABLE events (event_date TEXT)')
    start = datetime(2026, 12, 26)
    conn.executemany('INSERT INTO events VALUES (?)',
                     [(f'{start + timedelta(days=i):%Y-%m-%d} 20:00:00',) for i in range(20)])

    def days(date_filter):
        cond = Database._date_sql(date_filter)[0].replace("'now', 'localtime'", f"'{today}'")
        return [row[0][:10] for row in conn.execute(f'SELECT event_date FROM events WHERE {cond} ORDER BY 1')]

    assert days('this_weekend') == sorted({first, last})
    week = days('this_week')
    assert (week[0], week[-1]) == (today, last)


def test_show_without_a_closing_date_is_not_called_permanent():
    from src.data.models import NO_CLOSING_DATE
    from src.web.components import _date_chip, _event_json_ld, _format_event_date, events_list
    show = _event('Inaugural', 'Art', -100, 1)
    show = Event(title='Inaugural', category='Art', venue_name='Museum', event_date=show.event_date, end_date=NO_CLOSING_DATE)
    collection = _event('Collection', 'Art', -100, 9000)
    assert show.is_exhibition and show.is_open_ended and not show.is_permanent
    since = show.event_date
    assert _format_event_date(show) == f'On view since {since:%b %d, %Y}'
    chip = to_xml(_date_chip(show))
    assert f'SINCE {since:%b %-d}'.upper() in chip and '2099' not in chip
    assert 'endDate' not in _event_json_ld(show)
    html = to_xml(events_list([show, collection], show='exhibitions'))
    assert html.index('No closing date announced') < html.index('Permanent exhibitions')
