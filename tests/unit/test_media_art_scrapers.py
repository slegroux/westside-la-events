"""
Unit tests for the media-art and sound-art spaces (src/scrapers/media_art.py).

Offline: fetch_page / fetch_json serve small copies of each site's markup.
Dates are relative to today.
"""
import json
from datetime import datetime, timedelta, timezone

import pytest

from src.scrapers.media_art import (
    CoaxialArtsScraper, DatalandScraper, FulcrumArtsScraper, HumanResourcesScraper,
    MarcianoArtFoundationScraper, MusicheadGalleryScraper, TheBrickScraper,
)

pytestmark = pytest.mark.unit


def _day(n):
    return datetime.now().date() + timedelta(days=n)


def _long(d):
    return f'{d:%B} {d.day}, {d.year}'


def _run(cls, pages):
    scraper = cls()
    scraper.fetch_page = lambda url, retry=3: pages.get(url)
    return scraper.scrape()


@pytest.mark.parametrize('cls', [
    CoaxialArtsScraper, DatalandScraper, FulcrumArtsScraper,
    MarcianoArtFoundationScraper, MusicheadGalleryScraper, TheBrickScraper])
def test_unreachable_or_unrecognised_page_gives_no_events(cls):
    assert _run(cls, {}) == []
    scraper = cls()
    scraper.fetch_page = lambda url, retry=3: '<html><main><p>New site</p></main></html>'
    assert scraper.scrape() == []


# ---------------------------------------------------------------- DATALAND

def _dataland(*shows):
    items = [{'title': t, 'meta': {'slug': s}, 'date_start': a, 'date_end': b} for t, s, a, b in shows]
    payload = '7:["$",{"initialPosts":' + json.dumps({'items': items}) + ',"limit":20}]'
    cut = len(payload) // 2  # Next.js splits the payload mid-value
    return ''.join(f'<script>self.__next_f.push([1,{json.dumps(p)}])</script>' for p in (payload[:cut], payload[cut:]))


def test_dataland_reads_shows_from_the_split_payload():
    a, b, old = _day(-30), _day(30), _day(-5)
    html = _dataland(('Machine Dreams', 'machine-dreams', f'{a}T10:00:00-07:00', f'{b}T20:00:00-08:00'),
                     ('Closed Show', 'closed', f'{a}T10:00:00-07:00', f'{old}T20:00:00-08:00'),
                     ('Undated', 'undated', None, None))
    (e,) = _run(DatalandScraper, {'https://dataland.art/exhibitions': html})
    assert (e.title, e.event_date.date(), e.end_date.date()) == ('Machine Dreams', a, b)
    assert e.url == 'https://dataland.art/exhibitions/machine-dreams'
    assert e.region == 'beyond'
    assert not e.is_free and not e.price_note


# ---------------------------------------------------------------- Marciano

def _maf(prefix, slug, start, text, end=None):
    end_tag = f'<span content="{end}" itemprop="endDate"></span>' if end else ''
    start_tag = f'<span content="{start}" itemprop="startDate"></span>'
    return (f'<div class="{prefix}-listing__item"><img itemprop="image" src="https://i.example/{slug}.jpg">'
            f'<div class="{prefix}-listing__date">{text}{start_tag}{end_tag}</div>'
            f'<div class="{prefix}-listing__title"><a href="https://marcianoartfoundation.org/{prefix}/{slug}/">{slug}</a></div>'
            f'<div class="{prefix}-listing__summary"><p>About {slug}.</p></div></div>')


def test_marciano_events_and_shows():
    d, a, b = _day(10), _day(-20), _day(40)
    got = _run(MarcianoArtFoundationScraper, {
        'https://marcianoartfoundation.org/events/':
            _maf('event', 'listening', d, f'{_long(d)} | 4pm – 6pm') + _maf('event', 'past', _day(-9), 'x | 5:00pm'),
        'https://marcianoartfoundation.org/':
            _maf('exhibition', 'film', a, 'dates', b)
            + _maf('exhibition', 'permanent', a, 'dates', a + timedelta(days=9000)),
    })
    assert [e.title for e in got] == ['listening', 'film', 'permanent']
    talk, show, permanent = got
    assert permanent.is_permanent and not show.is_permanent
    assert talk.event_date == datetime(d.year, d.month, d.day, 16)
    assert talk.end_date.hour == 18
    assert not talk.is_free and not talk.price_note  # the site states no price
    assert (show.event_date.date(), show.end_date.date(), show.is_free) == (a, b, True)


# --------------------------------------------------------------- The Brick

def _dots(d):
    return f'{d.month}.{d.day}.{d:%y}'


def _grid(*slides):
    return '<div class="sqs-block gallery-block"><div class="sqs-gallery">' + ''.join(
        f'<div class="slide"><a href="{href}"><img data-src="https://i.example/x.jpg"></a>'
        f'<div class="image-slide-title">{cap}</div></div>' for cap, href in slides) + '</div></div>'


def _heading(text):
    return f'<div class="sqs-block html-block"><h2>{text}</h2></div>'


def test_the_brick_uses_caption_dates_and_detail_times():
    talk, gig, a, b = _day(10), _day(17), _day(-40), _day(20)
    pages = {
        'https://the-brick.org/events': '<main>' + _heading('Upcoming') + _grid(
            (f'A Talk | {_dots(talk)}', 'http://www.the-brick.org/talk'),
            (f'A Gig | {_dots(gig)}', '/gig'),
            ('No Date', '/nodate')) + _heading('Past Events') + _heading('2026')
            + _grid((f'Archived | {_dots(talk)}', '/archived')) + '</main>',
        'https://the-brick.org/exhibitions': '<main>' + _heading('Current')
            + _grid((f'The Show | {_dots(a)} - {_dots(b)}', '/show')) + '</main>',
        'https://the-brick.org/talk':
            f'<main><p>In Conversation:</p><p>A Talk</p><p>{talk:%A}, {talk:%B} {talk.day}, 7 pm</p>'
            '<p>The Brick</p><p>Free</p><p>Two artists talk.</p></main>',
        'https://the-brick.org/gig':
            f'<main><p>In Concert:</p><p>A Gig</p><p>{gig:%A}, {gig:%B} {gig.day}, Doors at 6:30 pm</p><p>$10</p></main>',
        'https://the-brick.org/show': '<main><h1>The Show</h1></main>',
    }
    got = {e.title: e for e in _run(TheBrickScraper, pages)}
    assert set(got) == {'A Talk', 'A Gig', 'The Show'}
    assert got['A Talk'].event_date == datetime(talk.year, talk.month, talk.day, 19)
    assert got['A Talk'].is_free and got['A Talk'].description == 'Two artists talk.'
    assert (got['A Talk'].category, got['A Gig'].category) == ('Art', 'Music')
    assert (got['A Gig'].event_date.hour, got['A Gig'].event_date.minute) == (18, 30)
    assert not got['A Gig'].is_free
    assert got['A Gig'].description.startswith('Doors at')
    assert (got['The Show'].event_date.date(), got['The Show'].end_date.date()) == (a, b)


def test_the_brick_keeps_an_event_whose_page_fails_without_a_time():
    d = _day(5)
    (e,) = _run(TheBrickScraper, {'https://the-brick.org/events': '<main>' + _grid((f'X | {_dots(d)}', '/x')) + '</main>'})
    assert e.event_date == datetime(d.year, d.month, d.day)


# --------------------------------------------------------- Human Resources

def _hri(title, start, end, all_day, text):
    return {'title': title, 'url': f'https://www.h-r.la/event/{title.lower()}/', 'all_day': all_day,
            'start_date': start, 'end_date': end, 'description': text, 'venue': [], 'cost': ''}


def test_human_resources_expands_stated_performances():
    a, b = _day(20), _day(21)
    scraper = HumanResourcesScraper()
    rows = [
        _hri('Dress', f'{a} 00:00:00', f'{b} 23:59:59', True,
             f'<p>{a:%A}, {a:%B} {a.day}, at 7:30 p.m. {b:%A}, {b:%B} {b.day}, at 7:30 p.m.</p><p>Doors at 7:15 p.m.</p>'),
        _hri('Residency', f'{a} 00:00:00', f'{b} 23:59:59', True, '<p>No times.</p>'),
        _hri('Screening', f'{a} 12:00:00', f'{a} 19:00:00', False, '<p>12-7pm</p>'),
    ]
    scraper.fetch_json = lambda url, **kw: {'events': rows, 'total_pages': 1}
    got = scraper.scrape()
    dress = [e for e in got if e.title == 'Dress']
    assert [e.event_date for e in dress] == [datetime(d.year, d.month, d.day, 19, 30) for d in (a, b)]
    assert len({e.url for e in dress}) == 2
    assert len([e for e in got if e.title == 'Residency']) == 1
    (film,) = [e for e in got if e.title == 'Screening']
    assert (film.event_date.hour, film.end_date.hour, film.category) == (12, 19, 'Film')
    assert all(e.region == 'beyond' and e.venue_name == 'Human Resources LA' for e in got)


# ----------------------------------------------------------------- Coaxial

def _coaxial(**ld):
    start = datetime.now(timezone.utc) + timedelta(days=12)
    data = {'@type': 'MusicEvent', 'name': 'Sound Night', 'startDate': start.isoformat(),
            'endDate': (start + timedelta(hours=1)).isoformat(),
            'location': {'name': 'Coaxial Arts Foundation'}, 'offers': {'price': '17.18'}, **ld}
    return _run(CoaxialArtsScraper, {
        'https://pools.events/o/coaxial_arts/':
            '<div class="ticketCard"><a href="/event/1/n/">i</a><a href="/event/1/n/">t</a></div>',
        'https://pools.events/event/1/n/': f'<script type="application/ld+json">{json.dumps(data)}</script>',
    })


def test_coaxial_event_from_json_ld():
    (e,) = _coaxial()
    assert (e.title, e.category, e.price, e.is_free) == ('Sound Night', 'Music', 17.18, False)
    assert e.event_date.tzinfo is None
    assert e.address == CoaxialArtsScraper.VENUE_ADDRESS


def test_coaxial_free_offsite_and_cancelled():
    (e,) = _coaxial(offers=[{'price': 0}], location={
        'name': 'Elsewhere', 'address': {'streetAddress': '1 Main St', 'addressLocality': 'Los Angeles', 'addressRegion': 'CA'},
        'geo': {'latitude': 34.05, 'longitude': -118.25}})
    assert e.is_free and e.price is None
    assert (e.venue_name, e.latitude) == ('Elsewhere', 34.05)
    assert _coaxial(eventStatus='https://schema.org/EventCancelled') == []


# ----------------------------------------------------------------- Fulcrum

def _card(title, dates, place='Fulcrum Arts'):
    return (f'<article class="post-card"><img src="https://i.example/a.jpg"><h2 class="entry-title"><a href="https://www.fulcrumarts.org/program/{title}/">'
            f'{title}</a></h2><div class="post-card--date-range">{dates}</div>'
            f'<div class="post-card--location">@ {place}</div><p>Text.</p></article>')


def test_fulcrum_cards():
    a, b, d = _day(-10), _day(25), _day(8)
    html = (_card('show', f'{_long(a)} – {_long(b)}') + _card('night', f'{_long(d)}, 6PM–10PM')
            + _card('yearless', f'{d:%B} {d.day}') + _card('offsite', _long(d), 'Arlington Garden')
            + _card('old', _long(_day(-3))))
    got = _run(FulcrumArtsScraper, {'https://www.fulcrumarts.org/exhibitions-programs/': html})
    assert [e.title for e in got] == ['show', 'night']
    assert (got[0].event_date.date(), got[0].end_date.date()) == (a, b)
    assert (got[1].event_date.hour, got[1].end_date.hour) == (18, 22)


# --------------------------------------------------------------- Musichead

def _banner(label, title, line, slug):
    return (f'<div class="media-with-content__inner"><img src="//musichead.com/{slug}.jpg"><span class="accent__text">{label}</span>'
            f'<h2 class="section-blocks__heading">{title}</h2><h2 class="section-blocks__heading">{line}</h2>'
            f'<a href="/blogs/events/{slug}">Learn More</a></div>')


def test_musichead_banners():
    a, b, d = _day(-15), _day(25), _day(9)
    html = '<main>' + _banner('Exhibition', 'Alt-90s', f'On view {a:%B} {a.day}, {a.year} — {_long(b)}', 'alt') \
        + _banner('Artist Talk', 'A Talk', f'{d:%A}, {d:%B} {d.day}, 6 PM', 'talk') \
        + _banner('Exhibition', 'TBA Show', 'Coming soon', 'tba') + '</main>'
    show, talk = _run(MusicheadGalleryScraper, {'https://musichead.com/pages/gallery-events': html})
    assert (show.event_date.date(), show.end_date.date(), show.category) == (a, b, 'Art')
    assert talk.event_date == datetime(d.year, d.month, d.day, 18)
    assert talk.description == 'Artist Talk: A Talk'
