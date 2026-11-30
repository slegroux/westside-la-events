"""
Unit tests for the Artlogic date-range and opening-reception parsers.

Pure functions, so no scraper or network is involved.
"""
from datetime import date, datetime

import pytest

from src.scrapers.artlogic import parse_date_range, parse_reception, parse_receptions


@pytest.mark.unit
@pytest.mark.parametrize('text,expected', [
    ('12 Sep 2026 - 9 Jan 2027', (date(2026, 9, 12), date(2027, 1, 9))),
    ('5 Dec 2026 - 15 May 2027', (date(2026, 12, 5), date(2027, 5, 15))),
    ('30 Jan - 20 Mar 2027', (date(2027, 1, 30), date(2027, 3, 20))),
    ('12 - 26 Dec 2026', (date(2026, 12, 12), date(2026, 12, 26))),
    # start month after end month, no start year: the start is the year before
    ('20 Nov - 9 Jan 2027', (date(2026, 11, 20), date(2027, 1, 9))),
    ('September 12 – December 5, 2026', (date(2026, 9, 12), date(2026, 12, 5))),
    ('December 10 – 13, 2026', (date(2026, 12, 10), date(2026, 12, 13))),
])
def test_parse_date_range(text, expected):
    assert parse_date_range(text) == expected


@pytest.mark.unit
@pytest.mark.parametrize('text', ['', 'Ongoing', '12 Sep 2026', 'Sept 2026 - Jan 2027', '31 Feb - 9 Mar 2027'])
def test_parse_date_range_rejects_unrecognised(text):
    assert parse_date_range(text) is None


SHOW = (date(2026, 12, 5), date(2027, 5, 15))


@pytest.mark.unit
@pytest.mark.parametrize('text,expected', [
    ('Opening Reception: December 5th, 2026, 3 pm - 5 pm', datetime(2026, 12, 5, 15, 0)),
    ('with an opening reception on Saturday, Dec 5, from 3:00 - 5:00 pm.', datetime(2026, 12, 5, 15, 0)),
    ('Opening Reception: Sat. December 5th - 4:00 - 7:00 pm', datetime(2026, 12, 5, 16, 0)),
    ('Opening Reception with the Artist: Saturday, Dec. 5 from 11 - 1 pm', datetime(2026, 12, 5, 11, 0)),
    ('Opening reception: Saturday, December 5, 6 pm', datetime(2026, 12, 5, 18, 0)),
])
def test_parse_reception(text, expected):
    assert parse_reception(text, *SHOW) == expected


@pytest.mark.unit
def test_parse_reception_year_comes_from_the_show_window():
    # Show runs Nov 2026 - Jan 2027; "January 9" can only be 2027.
    assert parse_reception('Reception: Saturday, January 9, 5 pm', date(2026, 11, 7), date(2027, 1, 30)) \
        == datetime(2027, 1, 9, 17, 0)


@pytest.mark.unit
@pytest.mark.parametrize('text', [
    '',
    'A show about receptions.',
    'Opening Reception: December 5th, 2026',                 # date but no time: not guessed
    'Opening Reception: Saturday, August 7, 3 pm',           # date outside the show's window
    'Opening Reception: November 20, 2026, 3 pm',            # more than 14 days before the start
    'Opening Reception: Saturday, June 5, 2027, 3 pm',       # after the show closes
    'Opening Reception: Saturday, Dec 5. Gallery hours 10 am - 5 pm daily',  # hours are not the reception time
])
def test_parse_reception_none_when_not_stated(text):
    assert parse_reception(text, *SHOW) is None


@pytest.mark.unit
def test_parse_receptions_kind_and_window_edges():
    text = ('Opening reception: Dec 5, 3 pm. Closing reception: May 15, 2027, 2 - 4 pm. '
            'Reception on Nov 21, 6 pm.')
    assert parse_receptions(text, *SHOW) == [
        (datetime(2026, 12, 5, 15, 0), 'Opening'),
        (datetime(2027, 5, 15, 14, 0), 'Closing'),
        (datetime(2026, 11, 21, 18, 0), ''),   # exactly 14 days before the start
    ]
    assert parse_receptions('Reception: Nov 20, 6 pm', *SHOW) == []   # 15 days before


@pytest.mark.unit
def test_reception_label_belongs_to_the_reception_the_date_follows():
    text = 'Opening reception for the artist and closing reception: December 20, 2-4 pm'
    assert parse_receptions(text, *SHOW) == [(datetime(2026, 12, 20, 14, 0), 'Closing')]
