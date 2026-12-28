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
    titles = [e.title for e in stocked.search_events(date_filter='on_view')]
    assert titles == ['ClosingSoon', 'GalleryShow', 'LongShow', 'Collection']


def test_on_view_tallies_match_the_list(stocked):
    categories, _, _ = stocked.get_filter_tallies(date_filter='on_view')
    assert sum(categories.values()) == len(stocked.search_events(date_filter='on_view')) == 3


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


# The date views: dated events in the list, exhibitions in the row below.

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


def _page(web, date_filter='today', time_of_day=None, **filters):
    events = web._fetch_events(date_filter=date_filter, time_of_day=time_of_day, **filters)
    shows, total = web._fetch_on_view(events, date_filter, time_of_day, **filters)
    return [e.title for e in events], [e.title for e in shows], total


def test_today_lists_events_openings_and_last_weeks_only(web):
    events, shows, total = _page(web)
    assert events[-1] == 'ClosingSoon'  # after the day's events
    assert set(events) == {'OpensToday', 'ShortRun', 'Talk', 'Gig', 'ClosingSoon'}
    assert shows == ['GalleryShow', 'LongShow', 'Collection', 'NewPermanent']
    assert total == 6


def test_evening_has_no_exhibitions(web):
    assert _page(web, time_of_day=['evening', 'night']) == (['Gig'], [], 0)


def test_long_shows_cannot_push_events_past_the_limit(web, stocked):
    for i in range(120):
        stocked.insert_event(_event(f'Show{i}', 'Art', -30 - i, 40 + i))
    events, shows, total = _page(web)
    assert {'Talk', 'Gig'} <= set(events) and len(events) == 5
    assert total == 126 and len(shows) == 124
    assert len(web._fetch_events(date_filter='on_view')) == 126


@pytest.mark.parametrize('date_filter', ['upcoming', 'tomorrow', 'this_week', 'this_weekend', 'this_month'])
def test_every_date_view_has_the_open_exhibitions(web, date_filter):
    _, shows, _ = _page(web, date_filter)
    assert {'GalleryShow', 'LongShow', 'Collection'} <= set(shows)


def test_specific_date_uses_that_day(web):
    day = (TODAY + timedelta(days=25)).strftime('%Y-%m-%d')
    events, shows, _ = _page(web, 'specific_date', specific_date=day)
    # On day 25 the two shows ending on day 30 are in their last week.
    assert set(events) == {'GalleryShow', 'LongShow'}
    assert shows == ['OpensToday', 'FutureShow', 'Collection', 'NewPermanent']


def test_closing_show_is_listed_under_its_closing_day(web):
    show = next(e for e in web._fetch_events() if e.title == 'ClosingSoon')
    assert show.listed_on.date() == show.end_date.date()
    assert show.event_date.date() == (TODAY - timedelta(days=40)).date()
    assert 'CLOSES' in to_xml(_date_chip(show))


def test_page_shows_the_row_and_its_count(web):
    from src.web.components import events_list
    events = web._fetch_events(date_filter='today')
    html = to_xml(events_list(events, on_view=web._fetch_on_view(events, 'today'), date_filter='today'))
    assert 'Found 5 events' in html and '6 exhibitions on view' in html
    assert 'Exhibitions on now' in html and 'See all 6' in html


def test_on_view_filter_separates_permanent_exhibitions(web):
    from src.web.components import events_list
    html = to_xml(events_list(web._fetch_events(date_filter='on_view'), date_filter='on_view'))
    order = [html.index(t) for t in ('Temporary exhibitions', 'LongShow', 'Permanent exhibitions', 'Collection')]
    assert order == sorted(order) and '6 exhibitions on view' in html


def test_date_chip_names_a_far_closing_year():
    far, near = _event('Far', 'Art', -10, 700), _event('Near', 'Art', -10, 60)
    assert str(far.end_date.year) in to_xml(_date_chip(far))
    assert str(near.end_date.year) not in to_xml(_date_chip(near)).split('title=')[0].split('</span>')[1]
