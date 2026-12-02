"""
Unit tests for the Craft Contemporary scraper.

Offline: fetch_page is replaced with trimmed copies of the WordPress program
archive (``div.program`` rows, ``link rel="next"`` pagination). Dates are
generated relative to today.
"""
from datetime import datetime, timedelta

import pytest

from src.scrapers.craft_contemporary import CraftContemporaryScraper

URL = CraftContemporaryScraper.PROGRAMS_URL


def _day(offset):
    return datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=offset)


def _program(day, slug, title, times='6:00pm - 8:00pm', cost='$12 public / members free',
             category='Makers Night'):
    return f'''
<div class="program">
  <p class="date">{day:%A}, {day:%B} {day.day}, {day.year}</p>
  <div class="program-row"><div class="image"><a href="https://www.craftcontemporary.org/programs/{slug}/"><img src="https://img.example/{slug}.jpg"></a></div>
  <div class="text"><p class="category"><a href="#">{category}</a></p>
    <h3><a href="https://www.craftcontemporary.org/programs/{slug}/">{title}</a></h3>
    <p class="time-price"><span>{times}</span><span>{cost}</span></p>
    <div class="excerpt">About {title}.</div></div></div>
</div>'''


def _page(programs, next_url=None):
    nxt = f'<link rel="next" href="{next_url}" />' if next_url else ''
    return f'<html><head>{nxt}</head><body><div class="programs-list">{"".join(programs)}</div></body></html>'


def _run(pages):
    fetched = []

    def fetch_page(url, retry=3):
        fetched.append(url)
        return pages.get(url)

    s = CraftContemporaryScraper()
    s.fetch_page = fetch_page
    events = s.scrape()
    return events, fetched


@pytest.mark.unit
def test_parses_program_row(mock_geocoding_service):
    day = _day(5)
    events, _ = _run({URL: _page([_program(day, 'embroidery', 'Maker Night: Embroidery')])})

    [e] = events
    assert e.title == 'Maker Night: Embroidery'
    assert e.event_date == day.replace(hour=18) and e.end_date == day.replace(hour=20)
    assert e.url == 'https://www.craftcontemporary.org/programs/embroidery/'
    assert e.image_url == 'https://img.example/embroidery.jpg'
    assert e.description == 'About Maker Night: Embroidery.'
    assert (e.price, e.price_note, e.is_free) == (12.0, '$12 public / members free', False)
    assert e.venue_name == 'Craft Contemporary'
    assert (e.latitude, e.longitude) == (34.0622644, -118.355555)
    assert e.region == 'westside'


@pytest.mark.unit
def test_price_variants(mock_geocoding_service):
    programs = [
        _program(_day(2), 'drop-in', 'Drop-in', cost='free with admission/ members free'),
        _program(_day(3), 'pwyw', 'Walk', cost='pay what you wish RSVP'),
        _program(_day(4), 'slide', 'Pigments', cost='sliding scale $25-40'),
        _program(_day(5), 'two', 'Pendants', cost='$25 public/ $20 member'),
        _program(_day(6), 'free', 'Open Day', cost='free'),
        _program(_day(7), 'none', 'No Price', cost=''),
    ]
    events, _ = _run({URL: _page(programs)})
    by_slug = {e.url.rstrip('/').rsplit('/', 1)[1]: e for e in events}

    assert (by_slug['drop-in'].price, by_slug['drop-in'].price_note) == (None, 'Free with admission/ members free')
    assert (by_slug['pwyw'].price, by_slug['pwyw'].price_note) == (None, 'Pay what you wish')
    assert (by_slug['slide'].price, by_slug['slide'].price_note) == (25.0, 'Sliding scale $25-40')
    assert by_slug['two'].price == 25.0  # the public price, not the member price
    assert by_slug['free'].is_free
    assert (by_slug['none'].price, by_slug['none'].price_note, by_slug['none'].is_free) == (None, '', False)


@pytest.mark.unit
def test_drops_past_and_member_programs(mock_geocoding_service):
    programs = [
        _program(_day(-3), 'past', 'Past Workshop'),
        _program(_day(2), 'members', 'Members Night', category='Member Events'),
        _program(_day(3), 'open', 'Open Program'),
    ]
    events, _ = _run({URL: _page(programs)})

    assert [e.title for e in events] == ['Open Program']


@pytest.mark.unit
def test_follows_next_links_up_to_three_pages(mock_geocoding_service):
    p2, p3, p4 = URL + 'page/2/', URL + 'page/3/', URL + 'page/4/'
    pages = {
        URL: _page([_program(_day(2), 'one', 'One')], next_url=p2),
        p2: _page([_program(_day(3), 'two', 'Two')], next_url=p3),
        p3: _page([_program(_day(4), 'three', 'Three')], next_url=p4),
        p4: _page([_program(_day(5), 'four', 'Four')]),
    }
    events, fetched = _run(pages)

    assert fetched == [URL, p2, p3]
    assert [e.title for e in events] == ['One', 'Two', 'Three']


@pytest.mark.unit
def test_repeated_permalink_gets_date_fragment(mock_geocoding_service):
    programs = [_program(_day(2), 'mir', 'Maker-in-Residence', times='12:00pm - 6:00pm'),
                _program(_day(16), 'mir', 'Maker-in-Residence', times='11:00am - 5:00pm'),
                _program(_day(4), 'solo', 'Solo')]
    events, _ = _run({URL: _page(programs)})

    urls = [e.url for e in events]
    assert urls[0] == f'https://www.craftcontemporary.org/programs/mir/#{_day(2):%Y-%m-%d}'
    assert urls[1] == f'https://www.craftcontemporary.org/programs/mir/#{_day(16):%Y-%m-%d}'
    assert urls[2] == 'https://www.craftcontemporary.org/programs/solo/'


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    assert _run({URL: '<html><body>nothing</body></html>'})[0] == []
    assert _run({})[0] == []


@pytest.mark.unit
def test_unreadable_date_skips_only_that_row(mock_geocoding_service):
    good = _program(_day(5), 'good', 'Good Night')
    bad = good.replace('good', 'bad').replace('Good Night', 'Bad Date')
    bad = bad.replace(f"{_day(5):%B} {_day(5).day}", 'February 30')
    events, _ = _run({'https://www.craftcontemporary.org/programs/': _page([bad, good])})
    assert [e.title for e in events] == ['Good Night']
