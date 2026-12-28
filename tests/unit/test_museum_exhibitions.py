"""Exhibition dates and listings, and the Getty and Bowers scrapers (offline)."""
import time
from datetime import date, datetime, timedelta

import pytest

from src.scrapers.base import BaseScraper
from src.scrapers.bowers import BowersScraper
from src.scrapers.getty import GettyCenterScraper, GettyVillaScraper
from src.scrapers.museum_exhibitions import (
    PERMANENT_RUN, Exhibitions, collect_exhibitions, parse_run, with_exhibitions,
)

TODAY = date(2026, 12, 27)
YEAR = date.today().year + 1  # listings below stay in the future


@pytest.fixture(autouse=True)
def _no_logos(monkeypatch):
    monkeypatch.setenv('SCRAPER_DISABLE_LOGOS', 'true')


@pytest.mark.parametrize('text,start,end', [
    ('Sep 20, 2026 – Jan 3, 2027', date(2026, 9, 20), date(2027, 1, 3)),
    ('Mar 14–Jul 11, 2027', date(2027, 3, 14), date(2027, 7, 11)),
    ('Nov 15 – Jan 3, 2027', date(2026, 11, 15), date(2027, 1, 3)),
    ('March 3 - 28, 2027', date(2027, 3, 3), date(2027, 3, 28)),
    ('September 25, 2027–July 23 2028', date(2027, 9, 25), date(2028, 7, 23)),
    ('September 5, 2026 to January 31, 2027', date(2026, 9, 5), date(2027, 1, 31)),
    ('March 27, 2027 ➽ August 29, 2027', date(2027, 3, 27), date(2027, 8, 29)),
    ('On view through May 30, 2027', TODAY, date(2027, 5, 30)),
    ('OPEN THROUGH APRIL 25, 2027', TODAY, date(2027, 4, 25)),
    ('Dec 20, 2026–Fall 2027', date(2026, 12, 20), date(2027, 9, 1)),
    ('Opening May 22, 2027', date(2027, 5, 22), None),
    ('Ongoing', *PERMANENT_RUN),
    ('April 4, 2026–Ongoing', *PERMANENT_RUN),
])
def test_parse_run(text, start, end):
    assert parse_run(text, TODAY)[:2] == (start, end)


@pytest.mark.parametrize('text', ['', 'Now Open', 'Special Exhibition', 'Mar 8 - Apr 2', 'Feb 30 - Mar 3, 2027'])
def test_no_date_is_made_up(text):
    assert parse_run(text, TODAY) is None


def test_long_run_with_a_closing_day_is_not_permanent():
    run = parse_run('September 30, 2021–October 24, 2027', TODAY)
    assert run == (TODAY, date(2027, 10, 24), 'On view since September 30, 2021.')


def _museum(pages, events=(), **overrides):
    cfg = dict(urls=('https://m.example/shows',), card='article', title='h3', date='p',
               venue=('LACMA', '5905 Wilshire Blvd, Los Angeles, CA 90036', 34.0639, -118.3592))

    @with_exhibitions(Exhibitions(**{**cfg, **overrides}))
    class Museum(BaseScraper):
        def __init__(self):
            super().__init__('Test Museum')

        def scrape(self):
            return list(events)

        def fetch_page(self, url, retry=3):
            result = pages.get(url)
            if isinstance(result, Exception):
                raise result
            return result
    return Museum()


def test_shows_are_added_to_the_events_and_listed_once():
    card = '<article><h3>Ada<br/>Light</h3><p>{}</p><a href="{}"></a><img src="/i.jpg"/></article>'
    html = (card.format(f'Jan 5–Mar 2, {YEAR}', '/a') + card.format(f'Jan 5–Mar 2, {YEAR}', '/a-again')
            + '<article><h3>Gone</h3><p>Jan 1–Feb 1, 2020</p><a href="/b"></a></article>'
            + '<article><h3>Undated</h3><p>Now Open</p><a href="/c"></a></article>')
    talk, show = _museum({'https://m.example/shows': html}, events=['talk']).scrape()
    assert talk == 'talk'
    assert (show.title, show.event_date, show.end_date) == ('Ada: Light', datetime(YEAR, 1, 5), datetime(YEAR, 3, 2))
    assert (show.url, show.image_url, show.price_note) == ('https://m.example/a', 'https://m.example/i.jpg', '')
    assert show.category == 'Art'  # any other category is hidden after 90 days


def test_dates_missing_from_the_card_come_from_the_shows_page():
    pages = {'https://m.example/shows': '<article><h3>Ada</h3><p>Special</p><a href="/a"></a></article>',
             'https://m.example/a': f'<main>April 26 - May 25, {YEAR}</main>'}
    show, = _museum(pages, detail='main').scrape()
    assert (show.event_date, show.end_date) == (datetime(YEAR, 4, 26), datetime(YEAR, 5, 25))


def test_a_broken_exhibitions_page_keeps_the_events():
    assert _museum({'https://m.example/shows': RuntimeError('boom')}, events=['talk']).scrape() == ['talk']
    assert _museum({}, events=['talk']).scrape() == ['talk']


def test_no_exhibitions_request_once_the_time_is_spent():
    museum = _museum({'https://m.example/shows': AssertionError('fetched')}, events=['talk'])
    museum._over_budget = lambda: True
    assert museum.scrape() == ['talk']
    assert not collect_exhibitions(museum, museum.EXHIBITIONS, started=time.monotonic() - 81)


def _getty(cls, calendar, exhibitions='', runs=''):
    scraper = cls()
    scraper.fetch_page_js = lambda url, **kw: calendar if 'calendar' in url else exhibitions
    scraper.fetch_page = lambda url, retry=3: runs if url.endswith('/exhibitions/') else (
        '<main>Jan 16 11am–3pm Free About Watch an artist at work. Event Categories</main>')
    return scraper.scrape()


def _getty_card(slug, when, where, cost='Free', kind='calendar'):
    return (f'<section class="m-event-card"><a href="https://www.getty.edu/{kind}/{slug}">'
            f'<h1 class="m-event-card__title">{slug} | en español</h1><img src="https://i.example/x.jpg"/>'
            f'<span class="m-event-card__main-date"> {when} </span>'
            f'<span class="m-event-card__meta--secondary"> {where} </span>'
            f'<span class="m-event-card__cost_text">{cost}</span></a></section>')


def test_getty_events_go_to_their_own_museum_with_the_stated_year():
    calendar = ''.join([
        _getty_card('mosaics', f'Jan 16, {YEAR}', 'Getty Villa'),
        _getty_card('talk', f'Mar 12, {YEAR}', 'Getty Center & Online', '$10'),
        _getty_card('stream', f'Mar 13, {YEAR}', 'Online'),
        _getty_card('daily-tour', 'Daily', 'Getty Villa'),
        _getty_card('last-year', 'Jan 16, 2025', 'Getty Villa'),
    ])
    villa, = _getty(GettyVillaScraper, calendar)
    assert (villa.title, villa.event_date, villa.end_date) == (
        'mosaics', datetime(YEAR, 1, 16, 11), datetime(YEAR, 1, 16, 15))
    assert (villa.is_free, villa.description) == (True, 'Watch an artist at work.')
    center, = _getty(GettyCenterScraper, calendar)
    assert (center.title, center.price, center.is_free, center.venue_name) == ('talk', 10.0, False, 'Getty Center')


def test_getty_exhibitions_take_their_run_from_the_structured_data():
    calendar = _getty_card('queens', f'Feb 3, {YEAR}', 'Getty Villa', kind='exhibitions')
    runs = ('<script type="application/ld+json">{"mainEntity": [{"itemListElement": [{"url": '
            f'"https://www.getty.edu/exhibitions/queens", "startDate": "{YEAR}-02-03", "endDate": "{YEAR}-05-02"'
            '}]}]}</script>')
    listed = (f'<section class="m-post"><a href="/exhibitions/derby"><h3 class="m-post__title">Derby</h3></a>'
              f'Jan 4 – Mar 14, {YEAR} Getty Villa</section>')
    derby, queens = _getty(GettyVillaScraper, calendar, listed, runs)
    assert (derby.title, derby.end_date) == ('Derby', datetime(YEAR, 3, 14))
    assert (queens.event_date, queens.end_date) == (datetime(YEAR, 2, 3), datetime(YEAR, 5, 2))
    assert _getty(GettyCenterScraper, calendar, listed, runs) == []


def test_bowers_reads_programs_and_exhibitions():
    program = ('<div class="eb-event-container"><a class="eb-event-title" href="/index.php/programs/talk">Talk</a>'
               f'<img src="/a b.jpg"/><div class="eb-event-date-info">01.09.{YEAR} <span>1:30 pm</span> - <span>3:30 pm</span></div>'
               '<div class="eb-event-location-info">{}</div><div class="eb-description-details">About Egypt.</div></div>')
    show = ('<div class="article-carousel-pro-text"><a href="/index.php/exhibitions">Current</a>'
            f'<h2><a href="/index.php/xie">Xie</a></h2><span class="field-value">OPEN THROUGH APRIL 25, {YEAR}</span></div>'
            '<div><img src="/p.jpg"/><div class="article-body"><h2><a href="/index.php/miao">Miao</a></h2>'
            '<span class="field-value">ONGOING</span></div></div>')
    pages = {BowersScraper.PROGRAMS_URL: program.format('Bowers Museum') + program.format('Offsite').replace('/talk', '/trip'),
             BowersScraper.EXHIBITIONS.urls[0]: show}
    scraper = BowersScraper()
    scraper.fetch_page = lambda url, retry=3: pages.get(url)
    talk, xie, miao = scraper.scrape()
    assert (talk.event_date, talk.end_date) == (datetime(YEAR, 1, 9, 13, 30), datetime(YEAR, 1, 9, 15, 30))
    assert (talk.region, talk.image_url) == ('beyond', 'https://www.bowers.org/a%20b.jpg')
    assert (xie.url, xie.end_date) == ('https://www.bowers.org/index.php/xie', datetime(YEAR, 4, 25))
    assert xie.event_date.date() - date.today() < timedelta(days=1)
    assert miao.is_permanent and miao.image_url == 'https://www.bowers.org/p.jpg'
