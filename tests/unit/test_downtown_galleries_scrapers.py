"""
Unit tests for the downtown and Frogtown sources (src/scrapers/downtown_galleries.py).

Offline: fetch_page serves small copies of each site's markup. Dates are
relative to today.
"""
from datetime import date, datetime, timedelta

import pytest

from src.scrapers.artlogic import parse_receptions
from src.scrapers.downtown_galleries import (
    ClockshopScraper, GalleryPlatformScraper, GhebalyScraper, LuisDeJesusScraper,
    NicodimScraper, NightGalleryScraper, VielmetterScraper, WildingCranScraper,
)

pytestmark = pytest.mark.unit


def _day(n):
    return datetime.now().date() + timedelta(days=n)


def _long(d):
    return f'{d:%B} {d.day}, {d.year}'


def _run(cls, pages, coords=(34.03, -118.23)):
    scraper = cls()
    scraper.fetch_page = lambda url, retry=3: pages.get(url)

    class Geo:
        geocode_with_fallback = staticmethod(lambda address, venue_name='': coords)
    scraper.geocoding_service = Geo()
    return scraper.scrape()


@pytest.mark.parametrize('cls', [
    ClockshopScraper, GalleryPlatformScraper, GhebalyScraper, LuisDeJesusScraper,
    NicodimScraper, NightGalleryScraper, VielmetterScraper, WildingCranScraper])
def test_unreachable_or_unrecognised_page_gives_no_events(cls):
    assert _run(cls, {}) == []
    scraper = cls()
    scraper.fetch_page = lambda url, retry=3: '<html><main><p>New site</p></main></html>'
    assert scraper.scrape() == []


def test_reception_from_x_to_y_starts_at_x():
    text = 'An opening reception will be held Saturday, January 16, from 4:00 to 7:00 p.m.'
    assert parse_receptions(text, date(2027, 1, 16), date(2027, 2, 27)) == [(datetime(2027, 1, 16, 16), 'Opening')]


def _entry(slug, h1, h2, a, b):
    return (f'<div class="entry"><a href="/exhibitions/{slug}"><h1>{h1}</h1><h2>{h2}</h2>'
            f'<h3>{_long(a)} – {_long(b)}</h3></a></div>')


def test_nicodim_keeps_only_los_angeles_shows():
    a, b = _day(-10), _day(20)
    html = '<div id="exhibitions-container">' + _entry('x', 'Ann: Oz', 'New York', a, b) \
        + _entry('y', 'Bea: Lent', 'Los Angeles', a, b) + '</div>'
    (e,) = _run(NicodimScraper, {'https://www.nicodimgallery.com/exhibitions': html})
    assert (e.title, e.event_date.date(), e.end_date.date(), e.region) == ('Bea: Lent', a, b, 'beyond')


def test_ghebaly_keeps_only_the_los_angeles_address():
    def li(slug, address):
        return (f'<li><a href="/exhibitions/{slug}/"><h2>{slug}</h2><span class="date">{_long(_day(-5))} - '
                f'{_long(_day(30))}</span></a>{address}</li>')
    html = '<div id="exhibitions-grid-current"><ul>' + li('la', '2245 E Washington Blvd, Los Angeles') \
        + li('ny', '391 Grand St, New York') + '</ul></div>'
    assert [e.title for e in _run(GhebalyScraper, {'https://ghebaly.com/exhibitions/current/': html})] == ['la']


def _night(listed, described):
    return {
        'https://www.nightgallery.ca/exhibitions':
            '<div class="custom-grid-exhibitions"><div class="entry"><a href="/exhibitions/s"><div class="title">ANN</div>'
            f'<span class="subtitle">Familiar</span><span class="date">{listed}</span></a></div></div>',
        'https://www.nightgallery.ca/exhibitions/s':
            f'<meta name="description" content="ANN\nFamiliar\n{described}\n\nNight Gallery is proud to present it.">',
    }


@pytest.mark.parametrize('listed_end,described_end', [(30, 30), (30, -2)])
def test_night_gallery_corrects_the_year_and_keeps_the_listed_closing_day(listed_end, described_end):
    a, b, other = _day(-20), _day(listed_end), _day(described_end)
    # The listing prints the wrong year; the page may keep the date from before an extension.
    listed = f'{a:%B} {a.day} - {b:%B} {b.day}, {b.year - 1}'.upper()
    (e,) = _run(NightGalleryScraper, _night(listed, f'{_long(a)} - {_long(other)}'))
    assert (e.title, e.event_date.date(), e.end_date.date()) == ('ANN: Familiar', a, b)
    assert e.description == 'Night Gallery is proud to present it.'


def _vielmetter(title, a, b, href=''):
    body = (f'<div><img src="https://i.example/x.jpg"></div><div class="pt-4"><p></p><p>{title}</p><p>'
            f'<nobr itemprop="startDate" content="{a}">x</nobr> — <nobr itemprop="endDate" content="{b}">y</nobr></p></div>')
    return f'<div>{f"<a href={href!r}>{body}</a>" if href else f"<div>{body}</div>"}</div>'


def test_vielmetter_shows_with_and_without_a_page():
    a, b, soon = _day(-10), _day(20), _day(12)
    page = 'https://vielmetter.com/exhibitions/ann/'
    got = _run(VielmetterScraper, {
        'https://vielmetter.com/exhibitions/': _vielmetter('Ann: Now', a, b, page)
            + _vielmetter('Bea: Next', soon, _day(60)) + _vielmetter('Cy: Past', _day(-90), _day(-40), '/c'),
        page: f'<body><main>Closing Reception: {b:%B} {b.day}, 4 – 6 pm Vielmetter Los Angeles is pleased to present Ann.</main></body>',
    })
    assert [e.title for e in got] == ['Ann: Now', 'Closing Reception: Ann: Now', 'Bea: Next']
    assert got[0].description == 'Vielmetter Los Angeles is pleased to present Ann.'
    assert (got[1].event_date.date(), got[1].event_date.hour) == (b, 16)
    assert got[2].url == 'https://vielmetter.com/exhibitions/#bea-next'


def test_clockshop_dates_places_and_categories():
    d, a = _day(15), datetime.now().date().replace(day=1) + timedelta(days=62)
    a = a.replace(day=10)

    def card(slug, title, when):
        return (f'<div class="grid-3"><img src="https://i.example/{slug}.jpg"><h2><a href="https://clockshop.org/event/{slug}/">'
                f'{title}</a></h2><p class="content-type">{when}</p><p class="description">Short…</p></div>')
    page = ('<body><div class="event-info-location"><p>Lewis MacAdams Park</p><p>2944 Gleneden Street</p>'
            '<p>Los Angeles, CA 90039</p></div><h4>Description</h4><p>Walk along the river.</p></body>')
    birds, room = _run(ClockshopScraper, {
        'https://clockshop.org/events/': '<div class="featured-grid">'
            + card('birds', 'Field Day: Birds', f'{_long(d)}, 9–11am')
            + card('room', 'Reading Room', f'{a:%B} 10–13, {a.year}')
            + card('old', 'Old', f'{_long(_day(-3))}, 9–11am') + card('tba', 'Undated', 'Spring') + '</div>',
        'https://clockshop.org/event/birds/': page,
    })
    assert (birds.event_date, birds.end_date) == (datetime(d.year, d.month, d.day, 9), datetime(d.year, d.month, d.day, 11))
    assert (birds.venue_name, birds.address) == ('Lewis MacAdams Park', '2944 Gleneden Street, Los Angeles, CA 90039')
    assert (birds.category, birds.description) == ('Community', 'Walk along the river.')
    assert (room.event_date.date(), room.end_date.date()) == (a, a + timedelta(days=3))
    assert (room.category, room.venue_name, room.is_free) == ('Art', 'Clockshop', False)


GP = 'https://www.galleryplatform.la'


def _gp(slug, title, d, time, gallery, *pills):
    return (f'<div data-uuid="{slug}"><img data-src="https://i.example/x.jpg"><div class="text-xl"><div class="font-bold">'
            f'<a href="{GP}/{slug}">{title}</a></div><div><div class="datetime"><span class="day">Friday</span>'
            f'<span class="date">{d:%b}. {d.day}, {d.year}</span><span class="time">{time}</span></div></div>'
            f'<div>{gallery}</div></div>' + ''.join(f'<span class="ui-pill">{p}</span>' for p in pills) + '</div>')


def _gp_page(address):
    return (f'<div class="details-table"><div class="details-table--row"><div class="details-table--row-title">Address</div>'
            f'<div><a>{address}</a></div></div></div><section class="text-body">About it.</section>')


def test_gallery_platform_skips_openings_other_scrapers_list():
    d = _day(14)
    pages = {f'{GP}/events': _gp('new', 'Ann', d, '6 – 8pm', 'Baert Gallery', 'Opening', 'Central')
             + _gp('ours', 'Bea', d, '6 – 8pm', 'Night Gallery', 'Opening', 'Downtown')
             + _gp('talk', 'Bea in conversation', d, '2pm', 'Night Gallery', 'Downtown')
             + _gp('nowhere', 'Cy', d, '6 – 8pm', 'Popup', 'Opening')
             + _gp('past', 'Dee', _day(-4), '6 – 8pm', 'Baert Gallery', 'Opening'),
             f'{GP}/new': _gp_page('4913 Clinton St, Los Angeles, CA 90004'),
             f'{GP}/talk': _gp_page('2050 Imperial St, Los Angeles, CA 90021')}
    opening, talk = _run(GalleryPlatformScraper, pages)
    assert (opening.title, opening.event_date.hour, opening.end_date.hour) == ('Opening Reception: Ann', 18, 20)
    assert (opening.venue_name, opening.is_free, opening.description) == ('Baert Gallery', True, 'About it.')
    assert (talk.title, talk.event_date.hour, talk.is_free, talk.region) == ('Bea in conversation', 14, False, 'beyond')


def test_gallery_platform_puts_a_westside_gallery_on_the_westside_tab():
    pages = {f'{GP}/events': _gp('w', 'Ann', _day(14), '', 'Somewhere', 'Opening'),
             f'{GP}/w': _gp_page('2525 Michigan Ave, Santa Monica, CA 90404')}
    (e,) = _run(GalleryPlatformScraper, pages, coords=(34.0283, -118.4677))
    assert e.region == 'westside' and e.event_date.hour == 0
