"""
Unit tests for the shared theater text parsers and the run-to-events rule
(src/scrapers/theater_runs.py). Pure functions use a fixed 'today'; the
run_events tests build dates relative to now, so nothing depends on PST/PDT.
"""
from datetime import date, datetime, timedelta

import pytest

from src.scrapers.theater_runs import (
    MAX_WEEKS, TheaterScraper, expand_weekly, fix_caps, now_la,
    parse_dark_dates, parse_dated_performances, parse_date_range,
    parse_weekly_schedule,
)

TODAY = date(2026, 12, 2)


@pytest.mark.unit
@pytest.mark.parametrize('text,expected', [
    ('Nov 13 - Dec 12, 2026', (date(2026, 11, 13), date(2026, 12, 12))),
    ('Nov 6, 2026 – Jan 17, 2027', (date(2026, 11, 6), date(2027, 1, 17))),
    ('November 12-December 13, 2026', (date(2026, 11, 12), date(2026, 12, 13))),
    ('November 19 to December 20, 2026', (date(2026, 11, 19), date(2026, 12, 20))),
    ('March 5-13, 2027', (date(2027, 3, 5), date(2027, 3, 13))),
    ('Dec 15, 2026 – Dec 15, 2026', (date(2026, 12, 15), date(2026, 12, 15))),
    ('JAN 14-FEB14', (date(2027, 1, 14), date(2027, 2, 14))),
    ('Dec 28 - Jan 3', (date(2026, 12, 28), date(2027, 1, 3))),
    ('Sunday, December 6th - 7:00pm', None),
    ('Dec 5 - 8pm', None),
    ('Dec 5 - 10pm', None),
    ('December 5 - 7', (date(2026, 12, 5), date(2026, 12, 7))),
])
def test_parse_date_range(text, expected):
    assert parse_date_range(text, TODAY) == expected


@pytest.mark.unit
def test_year_less_range_crossing_new_year_is_still_running_in_january():
    # The KRAMPUS run, read on Jan 2: it started last month, it does not start next December.
    assert parse_date_range('December 18 - January 3', date(2027, 1, 2)) == (
        date(2026, 12, 18), date(2027, 1, 3))
    assert parse_date_range('December 18 - January 3', date(2026, 12, 2)) == (
        date(2026, 12, 18), date(2027, 1, 3))
    # Once it has ended, it is not rolled a year ahead (start > 300 days away).
    assert parse_date_range('December 18 - January 3', date(2027, 1, 20)) is None


@pytest.mark.unit
def test_year_less_range_that_has_ended_is_not_rolled_into_next_year():
    assert parse_date_range('November 1 - November 20', date(2026, 11, 25)) is None
    # Still running (ends today or yesterday) and upcoming ranges are kept.
    assert parse_date_range('November 1 - November 20', date(2026, 11, 21)) == (
        date(2026, 11, 1), date(2026, 11, 20))
    assert parse_date_range('March 5 - 13', date(2026, 12, 2)) == (date(2027, 3, 5), date(2027, 3, 13))


@pytest.mark.unit
def test_parse_date_range_ignores_text_without_a_range():
    assert parse_date_range('Opening night is Saturday, November 7 at 8pm', TODAY) is None
    assert parse_date_range('', TODAY) is None


@pytest.mark.unit
def test_weekly_schedule_takes_only_explicit_day_and_time_phrases():
    sched = parse_weekly_schedule('Fri & Sat at 8pm, Sat & Sun at 2pm')
    assert sched == {4: [(20, 0)], 5: [(14, 0), (20, 0)], 6: [(14, 0)]}
    sched = parse_weekly_schedule('Thursdays at 7:00 PM\nSaturdays at 2:00 PM & 7:00 PM\nSundays at 2:00 PM')
    assert sched == {3: [(19, 0)], 5: [(14, 0), (19, 0)], 6: [(14, 0)]}
    assert parse_weekly_schedule('Every Friday & Saturday at 8pm') == {4: [(20, 0)], 5: [(20, 0)]}


@pytest.mark.unit
def test_weekly_schedule_rejects_dated_and_dayless_phrases():
    assert parse_weekly_schedule('Saturday, November 7 at 8pm') == {}
    assert parse_weekly_schedule('Sunday November 8 at 2pm') == {}
    assert parse_weekly_schedule('EVENINGS 7:30 PM, SUNDAY MATINEES 2:00 PM') == {}
    assert parse_weekly_schedule('The month at 8pm') == {}


@pytest.mark.unit
def test_dated_performances_resolve_years_inside_the_run():
    run = (date(2026, 11, 6), date(2027, 1, 17))
    text = ('Previews November 4 & 5 at 8pm\nSaturday, November 7 at 8pm, Sunday November 8 at 2pm\n'
            'Wednesday, January 13 at 7pm')
    got = parse_dated_performances(text, TODAY, *run)
    assert got == [
        datetime(2026, 11, 4, 20), datetime(2026, 11, 5, 20), datetime(2026, 11, 7, 20),
        datetime(2026, 11, 8, 14), datetime(2027, 1, 13, 19),
    ]


@pytest.mark.unit
def test_dated_performance_forms():
    assert parse_dated_performances('Sunday, December 6th – 7:00pm', TODAY) == [datetime(2026, 12, 6, 19)]
    assert parse_dated_performances('December 18th & 19th – 8pm', TODAY) == [
        datetime(2026, 12, 18, 20), datetime(2026, 12, 19, 20)]
    assert parse_dated_performances('MONDAY, DECEMBER 7TH, 2026 AT 7:15 P.M.', TODAY) == [datetime(2026, 12, 7, 19, 15)]
    assert parse_dated_performances('Thu, Nov 12th at 8:00 pm', date(2026, 11, 1)) == [datetime(2026, 11, 12, 20)]
    # A date with no time is not a performance.
    assert parse_dated_performances('December 18th & 19th', TODAY) == []


@pytest.mark.unit
def test_year_less_date_whose_weekday_disagrees_is_a_past_date_rolled_over():
    # PRT keeps closed runs in its menu. Oct 25 2026 was a Sunday; read in late
    # December it resolves to Oct 25 2027, a Monday: not a performance.
    assert parse_dated_performances('Sunday, October 25th at 3:00pm', date(2026, 12, 29)) == []
    # Nov 12 2026 was a Thursday; Nov 12 2027 is a Friday.
    assert parse_dated_performances('Thu, Nov 12th at 8:00 pm', date(2027, 1, 16)) == []
    # The same text read while the date is still ahead is a performance.
    assert parse_dated_performances('Sunday, October 25th at 3:00pm', date(2026, 10, 20)) == [
        datetime(2026, 10, 25, 15)]


@pytest.mark.unit
def test_dated_performances_inside_a_window_drop_dates_that_roll_to_next_year():
    # Weekday agrees (Oct 25 2027 is a Monday) but it is far beyond the window.
    window = (date(2026, 11, 29), date(2027, 4, 28))
    assert parse_dated_performances('Mon, Oct 25th at 8pm', date(2026, 12, 29)) != []
    assert parse_dated_performances('Mon, Oct 25th at 8pm', date(2026, 12, 29), *window) == []
    assert parse_dated_performances('Wed, Jan 6th at 8pm', date(2026, 12, 29), *window) == [
        datetime(2027, 1, 6, 20)]


@pytest.mark.unit
def test_year_less_date_far_ahead_is_rejected():
    # Next occurrence of Oct 1 from Dec 2 is ~10 months away: too far to trust.
    assert parse_dated_performances('October 1 at 8pm', TODAY) == []


@pytest.mark.unit
def test_weekly_schedule_expands_day_ranges():
    assert parse_weekly_schedule('Thu-Sat at 8pm') == {3: [(20, 0)], 4: [(20, 0)], 5: [(20, 0)]}
    assert parse_weekly_schedule('Thursday through Saturday @ 8pm, Sunday at 2pm') == {
        3: [(20, 0)], 4: [(20, 0)], 5: [(20, 0)], 6: [(14, 0)]}
    assert parse_weekly_schedule('Fri - Mon at 7pm') == {4: [(19, 0)], 5: [(19, 0)], 6: [(19, 0)], 0: [(19, 0)]}
    # Lists still take only the days named.
    assert parse_weekly_schedule('Thu & Sat at 8pm') == {3: [(20, 0)], 5: [(20, 0)]}


@pytest.mark.unit
@pytest.mark.parametrize('text,expected', [
    ('(Dark Dec 25)', {date(2026, 12, 25)}),
    ('(Dark, Dec 25)', {date(2026, 12, 25)}),
    ('(no show Dec 25th)', {date(2026, 12, 25)}),
    ('(No performance Dec 24 - Dec 26)', {date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 26)}),
    ('(No performances Dec 31, Jan 1)', {date(2026, 12, 31), date(2027, 1, 1)}),
    ('Dark Dec 25 without parentheses is not a note', set()),
])
def test_dark_date_phrasings(text, expected):
    assert parse_dark_dates(text, date(2026, 12, 4)) == expected


@pytest.mark.unit
def test_dark_dates_are_read_from_the_dark_note():
    text = 'Nov 13 - Dec 12, 2026  (Dark Thanksgiving Weekend, Nov 27 - Nov 29)'
    assert parse_dark_dates(text, date(2026, 11, 13)) == {
        date(2026, 11, 27), date(2026, 11, 28), date(2026, 11, 29)}
    assert parse_dark_dates('Nov 13 - Dec 12, 2026', date(2026, 11, 13)) == set()


@pytest.mark.unit
def test_expand_weekly_stays_inside_run_dark_dates_and_eight_weeks():
    sched = {4: [(20, 0)]}  # Fridays
    run = expand_weekly(date(2026, 11, 6), date(2027, 3, 31), sched, TODAY)
    assert run[0] == datetime(2026, 12, 4, 20)
    assert len(run) == MAX_WEEKS and run[-1] == datetime(2027, 1, 22, 20)  # Fridays, 8 weeks from Dec 2
    short = expand_weekly(date(2026, 12, 1), date(2026, 12, 12), sched, TODAY, dark={date(2026, 12, 4)})
    assert short == [datetime(2026, 12, 11, 20)]


@pytest.mark.unit
def test_expand_weekly_is_at_most_eight_weeks_when_today_is_a_performance_day():
    sched = {4: [(20, 0)]}
    friday = date(2026, 12, 4)
    run = expand_weekly(date(2026, 11, 6), date(2027, 3, 31), sched, friday)
    assert len(run) == MAX_WEEKS
    assert run[0] == datetime(2026, 12, 4, 20) and run[-1] == datetime(2027, 1, 22, 20)


@pytest.mark.unit
def test_fix_caps():
    assert fix_caps('CHILDREN OF THE WINTER KINGDOM') == 'Children of the Winter Kingdom'
    assert fix_caps('Mrs. Warren’s Profession') == 'Mrs. Warren’s Profession'


class _Stage(TheaterScraper):
    VENUE_NAME = 'Test Stage'
    VENUE_ADDRESS = '2055 S Sepulveda Blvd, Los Angeles, CA 90025'
    VENUE_LAT = 34.0421743
    VENUE_LNG = -118.4397225

    def __init__(self):
        super().__init__('Test Stage')

    def scrape(self):
        return []


def _days(n):
    return now_la().date() + timedelta(days=n)


@pytest.mark.unit
def test_run_with_weekly_schedule_makes_a_unique_event_per_performance():
    events = _Stage().run_events('Show', 'https://x.test/show', _days(-10), _days(20),
                                 schedule={4: [(20, 0)], 5: [(14, 0), (20, 0)]})
    assert events
    assert all(e.event_date.weekday() in (4, 5) for e in events)
    assert all(e.event_date >= now_la() - timedelta(hours=2) for e in events)
    assert len({e.url for e in events}) == len(events)
    assert all(e.category == 'Theater' and e.region == 'westside' for e in events)


@pytest.mark.unit
def test_run_without_schedule_is_one_event_spanning_the_run():
    events = _Stage().run_events('Season Show', 'https://x.test/s', _days(30), _days(60))
    assert len(events) == 1
    e = events[0]
    assert e.event_date.date() == _days(30) and e.end_date.date() == _days(60)
    assert e.event_date.hour == 0
    assert e.url == f'https://x.test/s#run-{_days(30):%Y-%m-%d}'


@pytest.mark.unit
def test_finished_run_and_past_listed_performances_are_dropped():
    assert _Stage().run_events('Old', 'https://x.test/o', _days(-20), _days(-1)) == []
    past = [datetime.combine(_days(-1), datetime.min.time()).replace(hour=20)]
    assert _Stage().run_events('Old', 'https://x.test/o', _days(-5), _days(5), performances=past) == []


@pytest.mark.unit
def test_price_note_by_weekday_overrides_the_run_note():
    events = _Stage().run_events('Show', 'https://x.test/show', _days(-10), _days(20),
                                 schedule={3: [(19, 0)], 5: [(20, 0)]},
                                 price_note_by_weekday={3: 'Pay what you can'})
    assert {e.event_date.weekday() for e in events} == {3, 5}
    assert all((e.price_note == 'Pay what you can') == (e.event_date.weekday() == 3) for e in events)


@pytest.mark.unit
def test_one_night_run_uses_single_time():
    events = _Stage().run_events('Reading', 'https://x.test/r', _days(9), _days(9), single_time=(19, 0))
    assert len(events) == 1 and events[0].event_date.hour == 19 and events[0].end_date is None
