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
