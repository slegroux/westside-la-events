"""
Unit tests for Giant Robot, TAG Gallery and Shoshana Wayne
(src/scrapers/westside_galleries.py). Offline; dates are relative to today.
"""
import html as html_lib
import json
from datetime import date, datetime, timedelta

import pytest

from src.scrapers.westside_galleries import (
    GiantRobotScraper, ShoshanaWayneScraper, TAGGalleryScraper, find_run,
)

pytestmark = pytest.mark.unit


def _day(n):
    return datetime.now().date() + timedelta(days=n)


def _md(d):
    return f'{d:%B} {d.day}'


def _long(d):
    return f'{_md(d)}, {d.year}'


@pytest.mark.parametrize('text,expected', [
    ('December 12, 2026 to January 2, 2027', (date(2026, 12, 12), date(2027, 1, 2))),
    ('Wednesday, January 6 through Friday, January 22, 2027', (date(2027, 1, 6), date(2027, 1, 22))),
    ('on view from November 14, 2026 through January 16, 2027, with', (date(2026, 11, 14), date(2027, 1, 16))),
    ('August 1 – 18, 2026', (date(2026, 8, 1), date(2026, 8, 18))),
    ('Friday, January 15, 2027', None),
    ('', None),
])
def test_find_run(text, expected):
    assert find_run(text) == expected


# ------------------------------------------------------------- Giant Robot

def _entry(title, body, slug='post', published=None):
    return (f'<entry><published>{published or _day(-3)}T10:00:00-08:00</published><link rel="alternate" href="https://www.giantrobot.com/{slug}"/>'
            f'<title>{title}</title><content type="html">{html_lib.escape(body)}</content></entry>')


def _giant_robot(*entries):
    scraper = GiantRobotScraper()
    scraper.fetch_page = lambda url, retry=3: '<feed>' + ''.join(entries) + '</feed>'
    return scraper.scrape()


def test_giant_robot_show_with_reception_at_the_store():
    a, b = _day(6), _day(30)
    show, reception = _giant_robot(_entry(
        f'FOREST GODS {a:%A} {_md(a)} 11 AM to 9 PM at Giant Robot Store Gallery',
        f'<p>Live tour at 11 AM PT. The opening reception takes place from 6–9 PM.</p><p>{_long(a)} to {_long(b)}</p>'
        '<p>2017 Sawtelle Blvd.</p><img src="https://i.example/f.jpg">'))
    assert (show.title, show.event_date.date(), show.end_date.date()) == ('FOREST GODS', a, b)
    assert show.region == 'westside' and show.address.startswith('2017 Sawtelle')
    assert show.image_url == 'https://i.example/f.jpg'
    assert reception.title == 'Opening Reception: FOREST GODS'
    assert reception.event_date == datetime(a.year, a.month, a.day, 18)
    assert reception.url != show.url


def test_giant_robot_one_day_event_from_the_title():
    d = _day(9)
    (e,) = _giant_robot(_entry(f'Art Konbini {d:%A} {_md(d)} 12–5 PM', '<p>A one-day market.</p>'))
    assert e.title == 'Art Konbini'
    assert (e.event_date, e.end_date.hour) == (datetime(d.year, d.month, d.day, 12), 17)
    assert e.address.startswith('2062 Sawtelle')


def test_giant_robot_skips_sales_past_and_untimed_posts():
    old, d = _day(-20), _day(9)
    assert _giant_robot(
        _entry('Post it art on Sale now!', '<p>Buy.</p>'),
        _entry(f'Old Show {_md(old)} 6-9 PM', '<p>x</p>', published=_day(-30)),
        _entry(f'Closed Show', f'<p>{_long(_day(-40))} to {_long(_day(-2))}</p>'),
        _entry(f'Some Show Begins {_md(d)}', '<p>No closing date.</p>'),
        _entry(f'Print Drop Online {_md(d)} 11 AM', '<p>x</p>'),
    ) == []


# --------------------------------------------------------------------- TAG

def _card(title, text):
    return (f'<div class="sqs-block-image"><img data-src="https://i.example/t.jpg"><div class="image-title"><p>{title}</p></div>'
            f'<div class="image-subtitle"><p>{text}</p></div></div>')


def _tag(home, upcoming=()):
    scraper = TAGGalleryScraper()
    pages = {'https://www.taggallery.net/': home,
             'https://www.taggallery.net/tag-events?format=json': json.dumps({'upcoming': list(upcoming)})}
    scraper.fetch_page = lambda url, retry=3: pages.get(url)
    return scraper.scrape()


def _tag_home(a, b, r):
    return (_card('L.A. OPEN', f'Awards Reception: <br>{r:%A}, {_md(r)}, 5 - 8 pm</p><p>'
                  f'Exhibition dates: {a:%A}, {_md(a)} through {b:%A}, {_long(b)}')
            + _card('Memberships', 'Join today'))


def test_tag_home_card_gives_show_and_reception():
    a, b, r = _day(10), _day(26), _day(13)
    show, reception = _tag(_tag_home(a, b, r))
    assert (show.title, show.event_date.date(), show.end_date.date()) == ('L.A. OPEN', a, b)
    assert show.region == 'westside'
    assert reception.event_date == datetime(r.year, r.month, r.day, 17)


def test_tag_collection_reception_is_not_listed_twice():
    a, b, r = _day(10), _day(26), _day(13)
    from src.scrapers.yearless import LA_TZ
    start = datetime(r.year, r.month, r.day, 17, tzinfo=LA_TZ)
    item = {'title': 'Gallery Reception', 'startDate': int(start.timestamp() * 1000),
            'endDate': int((start + timedelta(hours=3)).timestamp() * 1000), 'fullUrl': '/tag-events/r'}
    got = _tag(_tag_home(a, b, r), [item])
    assert [e.title for e in got] == ['Gallery Reception', 'L.A. OPEN']


def test_tag_unreachable():
    assert _tag(None) == []


# ----------------------------------------------------------- Shoshana Wayne

def _block(title, text):
    return ('<div class="sqs-block collectionlink-block"><img data-src="https://i.example/s.jpg">'
            f'<div class="collectionlink-title"><a href="/s">{title}</a></div>'
            f'<div class="collectionlink-description"><p>{text}</p></div></div>')


def _shoshana(html):
    scraper = ShoshanaWayneScraper()
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


def test_shoshana_wayne_reads_only_current_shows():
    a, b = _day(5), _day(40)
    text = (f'The exhibition is on view from {_long(a)} through {_long(b)}, with an opening reception on '
            f'{a:%A}, {_md(a)}, from 12–6 PM. More.')
    got = _shoshana('<div class="sqs-block html-block"><h2>Current</h2></div>' + _block('Jiha Moon', text)
                    + _block('Undated', 'Soon.') + '<div class="sqs-block html-block"><h2>Past</h2></div>'
                    + _block('Archived', text))
    assert [e.title for e in got] == ['Jiha Moon', 'Opening Reception: Jiha Moon']
    show, reception = got
    assert (show.event_date.date(), show.end_date.date(), show.url) == (a, b, 'https://www.shoshanawayne.com/s')
    assert reception.event_date == datetime(a.year, a.month, a.day, 12)


def test_shoshana_wayne_unreachable():
    assert _shoshana(None) == []
