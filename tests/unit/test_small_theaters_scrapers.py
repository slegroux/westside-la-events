"""
Offline tests for the six small-theater scrapers in small_theaters.py
(Odyssey, The Actors' Gang, Kentwood Players, Theatre 40, Pacific Resident
Theatre, Theatre Palisades). Fetches are replaced with small fixtures trimmed
to each site's markup; every date is built relative to today.
"""
from datetime import date, datetime, timedelta

import pytest

from src.scrapers import small_theaters, theater_runs

from src.scrapers.small_theaters import (
    ActorsGangScraper, KentwoodPlayersScraper, OdysseyTheatreScraper,
    PacificResidentTheatreScraper, Theatre40Scraper, TheatrePalisadesScraper,
)
from src.scrapers.theater_runs import now_la

MON = ['', 'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
       'September', 'October', 'November', 'December']


def _d(days):
    return now_la().date() + timedelta(days=days)


def _long(d):            # "December 4, 2026"
    return f"{MON[d.month]} {d.day}, {d.year}"


def _short(d):           # "Dec 4"
    return f"{MON[d.month][:3]} {d.day}"


def _run(scraper, pages):
    scraper.fetch_page = lambda url, retry=3: pages.get(url)
    return scraper.scrape()


def _next_weekday(start, weekday):
    d = start
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d


# -- Odyssey ---------------------------------------------------------------

def _odyssey_pages(start, end, extra_line=''):
    listing = (
        '<ul>'
        f'<li class="show-listing__show"><div class="show-listing__date">{_long(start)} &ndash; {_long(end)}</div>'
        '<div class="show-listing__title"><a href="https://odysseytheatre.com/whats-on/farce/">The Farce</a></div></li>'
        f'<li class="show-listing__show"><div class="show-listing__date">{_long(_d(-60))} &ndash; {_long(_d(-30))}</div>'
        '<div class="show-listing__title"><a href="https://odysseytheatre.com/whats-on/old/">Old Show</a></div></li>'
        '</ul>')
    detail = (
        '<html><body><h1>The Farce</h1><p>Buy Tickets</p><p>A farce for farce fans.</p>'
        '<h2>Dates / Tickets / Special Events</h2>'
        f'<p>{_long(start)} &ndash; {_long(end)}</p><p>Every Friday &amp; Saturday at 8pm</p>'
        f'<p>Sunday at 2pm</p>{extra_line}<h2>Credits / Cast / Crew</h2><p>Written by X</p></body></html>')
    return {'https://odysseytheatre.com/whats-on/': listing,
            'https://odysseytheatre.com/whats-on/farce/': detail}


@pytest.mark.unit
def test_odyssey_generates_the_stated_weekly_schedule_within_eight_weeks():
    start, end = _d(-10), _d(120)
    events = _run(OdysseyTheatreScraper(), _odyssey_pages(start, end))
    assert events and {e.title for e in events} == {'The Farce'}
    assert {(e.event_date.weekday(), e.event_date.hour) for e in events} == {(4, 20), (5, 20), (6, 14)}
    assert max(e.event_date for e in events).date() <= _d(57)
    assert all(e.event_date >= now_la() - timedelta(hours=2) for e in events)
    assert len({e.url for e in events}) == len(events)
    assert events[0].description == 'A farce for farce fans.'
    assert events[0].region == 'westside' and events[0].category == 'Theater'


@pytest.mark.unit
def test_odyssey_adds_dated_special_performance_and_skips_finished_runs():
    extra_day = _d(20)
    extra = f"<p>{extra_day:%A}, {MON[extra_day.month]} {extra_day.day} at 7pm</p>"
    events = _run(OdysseyTheatreScraper(), _odyssey_pages(_d(-10), _d(60), extra))
    assert datetime.combine(extra_day, datetime.min.time()).replace(hour=19) in {e.event_date for e in events}
    assert 'Old Show' not in {e.title for e in events}


@pytest.mark.unit
def test_odyssey_one_night_run_takes_its_start_time():
    day = _d(14)
    listing = ('<li class="show-listing__show"><div class="show-listing__date">'
               f'{_long(day)} &ndash; {_long(day)}</div><div class="show-listing__title">'
               '<a href="https://odysseytheatre.com/whats-on/names/">The Names</a></div></li>')
    detail = ('<h2>Dates / Tickets / Special Events</h2><p>One-time benefit.</p><p>Tickets $50</p>'
              '<p>Performance begins at 7pm</p><h2>Credits / Cast / Crew</h2>')
    events = _run(OdysseyTheatreScraper(), {'https://odysseytheatre.com/whats-on/': listing,
                                            'https://odysseytheatre.com/whats-on/names/': detail})
    assert len(events) == 1
    assert events[0].event_date.hour == 19 and events[0].price == 50.0


@pytest.mark.unit
def test_odyssey_unrecognised_page():
    assert _run(OdysseyTheatreScraper(), {'https://odysseytheatre.com/whats-on/': '<p>nothing</p>'}) == []
    assert _run(OdysseyTheatreScraper(), {}) == []


# -- The Actors' Gang -------------------------------------------------------

def _ag_block(alt, href, body):
    return (f'<div class="carousel-item about-event"><a href="{href}"><img alt="{alt}" src="/x.jpg"/></a>'
            f'<p><strong>{alt}</strong></p><p>{body}</p></div>')


@pytest.mark.unit
def test_actors_gang_run_and_standing_late_night_fridays():
    start, end = _d(-5), _d(14)
    run = _ag_block('CHILDREN OF THE WINTER KINGDOM', 'https://tix.example/p/1',
                    f"A holiday show. Make a trip to Glassenvale your new family tradition! DATES:<br>"
                    f"{_long(start).replace(',', '')} to {_long(end)}<br>Thursdays at 7:00 PM<br>"
                    "Saturdays at 2:00 PM &amp; 7:00 PM<br>Sundays at 2:00 PM")
    late = _ag_block('LATE NIGHT FRIDAYS', 'https://tix.example/p/2',
                     "Every Friday at 9 pm, come see something new. All shows are Pay What You Can!")
    events = _run(ActorsGangScraper(), {'https://theactorsgang.com/events': f'<main>{run}{late}</main>'})
    kids = [e for e in events if e.title == 'Children of the Winter Kingdom']
    late_n = [e for e in events if e.title == 'Late Night Fridays']
    assert kids and late_n
    assert {e.event_date.weekday() for e in kids} <= {3, 5, 6}
    assert max(e.event_date for e in kids).date() <= end
    assert all(e.category == 'Family' for e in kids) and all(e.category == 'Theater' for e in late_n)
    assert all(e.event_date.weekday() == 4 and e.event_date.hour == 21 for e in late_n)
    assert len(late_n) <= 9 and late_n[0].price_note == 'Pay what you can'
    assert events[0].region == 'westside'


@pytest.mark.unit
def test_actors_gang_pay_what_you_can_only_on_the_named_weekday():
    run = _ag_block('CHILDREN OF THE WINTER KINGDOM', 'https://tix.example/p/1',
                    f"DATES:<br>{_long(_d(-5)).replace(',', '')} to {_long(_d(20))}<br>"
                    "Thursdays at 7:00 PM<br>Saturdays at 2:00 PM &amp; 7:00 PM<br>Sundays at 2:00 PM<br>"
                    "Thursdays are always pay-what-you-can!")
    events = _run(ActorsGangScraper(), {'https://theactorsgang.com/events': f'<main>{run}</main>'})
    assert {e.event_date.weekday() for e in events} == {3, 5, 6}
    for e in events:
        assert e.price_note == ('Pay what you can' if e.event_date.weekday() == 3 else ''), e.event_date


@pytest.mark.unit
def test_actors_gang_block_without_dates_or_schedule_is_skipped():
    block = _ag_block('SOMETHING', 'https://tix.example/p/3', 'A show with no stated dates.')
    assert _run(ActorsGangScraper(), {'https://theactorsgang.com/events': block}) == []
    assert _run(ActorsGangScraper(), {'https://theactorsgang.com/events': '<p>x</p>'}) == []


# -- Kentwood Players -------------------------------------------------------

@pytest.mark.unit
def test_kentwood_current_show_skips_dark_dates_and_future_shows_span_runs():
    start, end = _d(-5), _d(25)
    dark_start = _next_weekday(_d(5), 4)          # a Friday
    dark_end = dark_start + timedelta(days=2)
    current = (f'<p>Kentwood Players presents</p><p>She Loves Me</p><p>Book by Joe Masteroff</p>'
               f'<p>{_short(start)} - {_short(end)}, {end.year} (Dark Test Weekend, {_short(dark_start)} - {_short(dark_end)})</p>'
               '<p>Fri &amp; Sat at 8pm, Sat &amp; Sun at 2pm</p>')
    fs, fe = _d(90), _d(115)
    upcoming = (f'<p>Kentwood Players Upcoming Shows</p><p>{MON[fs.month]} {fs.day} – {MON[fe.month]} {fe.day}, {fe.year}</p>'
                '<p>Constellations</p><p>by Nick Payne</p>')
    events = _run(KentwoodPlayersScraper(), {
        'https://kentwoodplayers.org/current.aspx': current,
        'https://kentwoodplayers.org/upcoming_productions.aspx': upcoming})
    shows = [e for e in events if e.title == 'She Loves Me']
    assert shows and all(e.event_date.date() <= end for e in shows)
    assert not any(dark_start <= e.event_date.date() <= dark_end for e in shows)
    assert {(e.event_date.weekday(), e.event_date.hour) for e in shows} <= {(4, 20), (5, 20), (5, 14), (6, 14)}
    future = [e for e in events if e.title == 'Constellations']
    assert len(future) == 1
    assert future[0].event_date.date() == fs and future[0].end_date.date() == fe
    assert future[0].description.endswith('by Nick Payne')
    assert future[0].region == 'westside'


@pytest.mark.unit
def test_kentwood_finished_run_and_empty_pages():
    old = (f'<p>Kentwood Players presents</p><p>Old Show</p><p>{_short(_d(-40))} - {_short(_d(-10))}, {_d(-10).year}</p>'
           '<p>Fri &amp; Sat at 8pm</p>')
    assert _run(KentwoodPlayersScraper(), {'https://kentwoodplayers.org/current.aspx': old}) == []
    assert _run(KentwoodPlayersScraper(), {'https://kentwoodplayers.org/current.aspx': '<p>x</p>'}) == []


# -- Theatre 40 -------------------------------------------------------------

def _t40_page(title, start, end, evening_days, matinee_days, with_year=True):
    year = f', {end.year}' if with_year else ''
    def days(ds):
        return ', '.join(str(d.day) for d in ds)
    month = lambda ds: MON[ds[0].month].upper()
    return (f'<html><head><title>{title} by Someone | Theatre 40 Beverly Hills</title>'
            '<meta name="description" content="A classic play."></head><body>'
            f'<h1>{title}</h1>'
            f'<p>{MON[start.month]} {start.day}-{MON[end.month]} {end.day}{year}</p>'
            '<h6>PERFORMANCE CALENDAR</h6><h3>7:30 PM</h3><span>EVENING PERFORMANCES</span>'
            f'<p>{month(evening_days)}</p><p>{days(evening_days)}</p>'
            f'<h3>2:00 PM</h3><span>MATINEES</span><p>{month(matinee_days)}</p><p>{days(matinee_days)}</p>'
            '<p>$35</p><p>PER TICKET</p><p>BOX OFFICE</p><p>310-364-0535</p></body></html>')


@pytest.mark.unit
def test_theatre_40_reads_the_dated_performance_calendar():
    fri, sat = _next_weekday(_d(3), 4), _next_weekday(_d(3), 4) + timedelta(days=1)
    sun = sat + timedelta(days=1)
    start, end = _d(-2), sun + timedelta(days=14)
    pages = {
        'https://theatre40.org/productions/': '<a href="https://theatre40.org/productions/heiress/">Heiress</a>'
                                               '<a href="https://theatre40.org/about/">About</a>',
        'https://theatre40.org/productions/heiress/': _t40_page('The Heiress', start, end, [fri, sat], [sun]),
    }
    events = _run(Theatre40Scraper(), pages)
    got = sorted((e.event_date.date(), e.event_date.hour, e.event_date.minute) for e in events)
    assert got == sorted([(fri, 19, 30), (sat, 19, 30), (sun, 14, 0)])
    assert all(e.title == 'The Heiress' and e.price == 35.0 for e in events)
    assert events[0].description == 'A classic play.'
    assert events[0].region == 'westside'


@pytest.mark.unit
def test_theatre_40_calendar_line_with_a_typo_keeps_its_dates():
    fri = _next_weekday(_d(3), 4)
    sat = fri + timedelta(days=1)
    page = _t40_page('The Dream', _d(-2), sat + timedelta(days=14), [fri, sat], [fri, sat])
    # The site printed "4. 11, 18" for "4, 11, 18".
    page = page.replace(f'<p>{fri.day}, {sat.day}</p>', f'<p>{fri.day}. {sat.day}</p>')
    assert f'{fri.day}. {sat.day}' in page
    pages = {
        'https://theatre40.org/productions/': '<a href="https://theatre40.org/productions/dream/">Dream</a>',
        'https://theatre40.org/productions/dream/': page,
    }
    got = sorted(e.event_date.date() for e in _run(Theatre40Scraper(), pages))
    assert got == [fri, fri, sat, sat]  # an evening and a matinee each day


@pytest.mark.unit
def test_theatre_40_past_calendar_and_page_without_calendar():
    past = [_d(-9), _d(-8)]
    pages = {
        'https://theatre40.org/productions/': '<a href="https://theatre40.org/productions/old/">Old</a>'
                                               '<a href="https://theatre40.org/productions/bare/">Bare</a>',
        'https://theatre40.org/productions/old/': _t40_page('Old', _d(-12), _d(-5), past, past),
        'https://theatre40.org/productions/bare/': '<html><head><title>Bare | Theatre 40</title></head><body>soon</body></html>',
    }
    assert _run(Theatre40Scraper(), pages) == []
    assert _run(Theatre40Scraper(), {}) == []


@pytest.mark.unit
def test_theatre_40_page_without_a_year_is_skipped_not_moved_to_next_year():
    ds = [_d(40), _d(41)]
    pages = {
        'https://theatre40.org/productions/': '<a href="https://theatre40.org/productions/lake/">Lake</a>',
        'https://theatre40.org/productions/lake/': _t40_page('Lake', _d(38), _d(60), ds, ds, with_year=False),
    }
    assert _run(Theatre40Scraper(), pages) == []


# -- Pacific Resident Theatre -----------------------------------------------

def _prt_home(pages):
    items = ''.join(f'<li><a href="{u}"><span>{t}</span></a></li>' for u, t in pages)
    return ('<ul><li><a href="https://pacificresidenttheatre.org/now-playing/"><span>Now Playing</span></a>'
            f'<ul class="sub-menu">{items}</ul></li></ul>')


def _ordinal(d):
    return f"{MON[d.month]} {d.day}{'th' if 10 < d.day % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(d.day % 10, 'th')}"


@pytest.mark.unit
def test_prt_mainstage_dated_showtimes_with_sold_out_and_a_concert_card():
    p = 'https://pacificresidenttheatre.org/'
    d1, d2 = _d(5), _d(6)
    mainstage = ('<html><title>Mrs. Warren&#039;s Profession -</title><body><h2>Dates and Times</h2>'
                 f'<p>{d1:%a}, {_ordinal(d1)} at 8:00 pm</p><p>SOLD OUT</p>'
                 f'<p>{d2:%a}, {_ordinal(d2)} at 3:00 pm</p><p>(310) 822-8392</p></body></html>')
    concert_day = _d(9)
    now_playing = (
        '<div class="vc_inner"><div data-testid="text-content"><p>An intimate holiday gathering.</p></div>'
        f'<p><strong>{concert_day:%A}, {_ordinal(concert_day)} &ndash; 7pm</strong></p>'
        '<p><strong>Tickets: $20</strong></p><a href="https://eb.example/govan">Book Tickets</a>'
        f'<a href="{p}sunday-concert-series/">Learn More</a></div>')
    concert_page = (f'<p><strong>Govan + Friends</strong></p><p><strong>{concert_day:%A}, {_ordinal(concert_day)} &ndash; 7:00pm</strong></p>')
    pages = {
        p[:-1]: _prt_home([(p + 'mrs-warrens-profession/', 'Mrs. Warren’s Profession'),
                           (p + 'sunday-concert-series/', 'Concerts')]),
        p + 'mrs-warrens-profession/': mainstage,
        p + 'sunday-concert-series/': concert_page,
        p + 'now-playing/': now_playing,
    }
    events = _run(PacificResidentTheatreScraper(), pages)
    mrs = sorted((e for e in events if e.title.startswith('Mrs.')), key=lambda e: e.event_date)
    assert [(e.event_date.date(), e.event_date.hour, e.price_note) for e in mrs] == [
        (d1, 20, 'Sold out'), (d2, 15, '')]
    concert = [e for e in events if e.title == 'Govan + Friends']
    assert len(concert) == 1
    assert concert[0].event_date == datetime(concert_day.year, concert_day.month, concert_day.day, 19)
    assert concert[0].price == 20.0 and concert[0].url == f"https://eb.example/govan#{concert[0].event_date:%Y-%m-%dT%H:%M}"
    assert concert[0].region == 'westside'


def _freeze_prt_clock(monkeypatch):
    fixed = lambda: datetime(2026, 12, 29, 12, 0)
    monkeypatch.setattr(small_theaters, 'now_la', fixed)
    monkeypatch.setattr(theater_runs, 'now_la', fixed)


@pytest.mark.unit
def test_prt_closed_run_dates_do_not_roll_into_next_year(monkeypatch):
    _freeze_prt_clock(monkeypatch)  # a Tuesday in late December
    p = 'https://pacificresidenttheatre.org/'
    mainstage = ('<h2>Dates and Times</h2>'
                 '<p>Sunday, October 25th at 3:00pm</p>'   # Oct 25 2027 is a Monday: weekday disagrees
                 '<p>Monday, October 25th at 8:00pm</p>'   # weekday agrees, but ten months away
                 '<p>Wed, Jan 6th at 8:00 pm</p>'          # a real upcoming performance
                 '<p>(310) 822-8392</p>')
    pages = {p[:-1]: _prt_home([(p + 'lear/', 'Poor Poor Lear')]), p + 'lear/': mainstage}
    events = _run(PacificResidentTheatreScraper(), pages)
    assert [e.event_date for e in events] == [datetime(2027, 1, 6, 20)]


@pytest.mark.unit
def test_prt_card_without_a_usable_title_is_skipped_not_called_concerts():
    p = 'https://pacificresidenttheatre.org/'
    day = _d(9)
    card = lambda extra: (
        '<div class="vc_inner"><div data-testid="text-content"><p>A holiday evening.</p></div>'
        f'{extra}<p><strong>{day:%A}, {_ordinal(day)} &ndash; 7pm</strong></p>'
        '<a href="https://eb.example/govan-friends-tickets">Book Tickets</a>'
        f'<a href="{p}sunday-concert-series/">Learn More</a></div>')
    # The detail page no longer lists this date, so its menu name "Concerts" is all that is left.
    detail = f'<p><strong>Some Other Night</strong></p><p><strong>{_d(30):%A}, {_ordinal(_d(30))} &ndash; 7:00pm</strong></p>'
    home = _prt_home([(p + 'sunday-concert-series/', 'Concerts')])

    def scrape(extra):
        return _run(PacificResidentTheatreScraper(), {
            p[:-1]: home, p + 'sunday-concert-series/': detail,
            p + 'now-playing/': f'<div>{card(extra)}</div>'})

    assert scrape('<p><strong>Concert</strong></p>') == []
    named = scrape('<p><strong>Special Event</strong></p><h3>Govan &amp; Friends</h3>')
    assert [e.title for e in named] == ['Govan & Friends']


@pytest.mark.unit
def test_prt_stops_fetching_when_the_time_budget_is_used_up():
    p = 'https://pacificresidenttheatre.org/'
    fetched = []

    def fetch_page(url, retry=3):
        fetched.append((url, retry))
        return _prt_home([(p + 'a/', 'A'), (p + 'b/', 'B')]) if url == p[:-1] else '<p>nothing</p>'

    scraper = PacificResidentTheatreScraper()
    scraper.SCRAPE_BUDGET_SECONDS = 0
    scraper.fetch_page = fetch_page
    assert scraper.scrape() == []
    assert fetched == [(p[:-1], 1)]   # the home page only, with no retries
    # With time to spare every page is fetched, still without retries.
    fetched.clear()
    scraper = PacificResidentTheatreScraper()
    scraper.fetch_page = fetch_page
    scraper.scrape()
    assert [u for u, _ in fetched] == [p[:-1], p + 'a/', p + 'b/', p + 'now-playing/']
    assert all(r == 1 for _, r in fetched)


@pytest.mark.unit
def test_prt_past_run_and_missing_pages():
    p = 'https://pacificresidenttheatre.org/'
    old = _d(-20)
    mainstage = f'<h2>Dates and Times</h2><p>{old:%a}, {_ordinal(old)} at 8:00 pm</p>'
    pages = {p[:-1]: _prt_home([(p + 'old/', 'Old')]), p + 'old/': mainstage}
    assert _run(PacificResidentTheatreScraper(), pages) == []
    assert _run(PacificResidentTheatreScraper(), {}) == []


# -- Theatre Palisades ------------------------------------------------------

@pytest.mark.unit
def test_theatre_palisades_announcement_at_a_borrowed_venue():
    day = _d(14)
    html = (f'<div><p><strong>{_short(day)} | <a href="https://maps.example"><strong>Morgan-Wixson Theatre</strong></a></strong><br/>'
            '<strong><em>It’s a Wonderful Life</em> by Joe Landry</strong></p></div>'
            '<div><a href="https://app.arts-people.com/index.php?show=370421">Make Your FREE Reservation</a></div>'
            '<div>7:30 PM (Pre-show treats begin at 7:00 PM)</div>')
    events = _run(TheatrePalisadesScraper(), {'https://theatrepalisades.org': html})
    assert len(events) == 1
    e = events[0]
    assert e.title == 'It’s a Wonderful Life'
    assert e.event_date == datetime(day.year, day.month, day.day, 19, 30)
    assert e.venue_name == 'Morgan-Wixson Theatre' and e.is_free and e.region == 'westside'
    assert e.url.startswith('https://app.arts-people.com/index.php?show=370421#')


@pytest.mark.unit
def test_theatre_palisades_unknown_venue_and_empty_page():
    day = _d(14)
    html = (f'<p><strong>{_short(day)} | Some Other Hall</strong><br/><strong><em>A Play</em></strong></p>'
            '<a href="https://app.arts-people.com/index.php?show=1">Tickets</a><div>8:00 PM</div>')
    assert _run(TheatrePalisadesScraper(), {'https://theatrepalisades.org': html}) == []
    assert _run(TheatrePalisadesScraper(), {'https://theatrepalisades.org': '<p>Rebuilding</p>'}) == []
