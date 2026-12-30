"""Lucas Museum scraper (offline): fetch_page serves copies of the site's markup."""
from datetime import date, datetime, timedelta
from unittest.mock import patch

import pytest

from src.scrapers.lucas_museum import LucasMuseumScraper, heading_day, is_holiday_closure
from tests.unit.museum_helpers import future

EVENTS = LucasMuseumScraper.EVENTS_URL
FILM = 'Film Program'


def _open_day(days):
    """A day at least `days` ahead on which the museum isn't closed for a holiday."""
    day = future(days)
    while is_holiday_closure(day.date()):
        day += timedelta(days=1)
    return day


def _heading(day):
    return f'{day:%a}, {day:%b} {day.day}'


def _card(slug, title, kind=FILM, hours='10:15 AM - 5:00 PM'):
    return (f'<li><article><div><span class="f-label-02"> {kind} </span>'
            f'<a href="https://lucasmuseum.org/events/{slug}"><h3>{title}</h3></a>'
            f'<div><span> {hours} </span></div></div><img src="/media/{slug}.png?width=815"/></article></li>')


def _day(heading, *cards):
    return f'<li><div><h2>{heading}</h2></div><ul>{"".join(cards)}</ul></li>'


def _listing(*days, types=((1, FILM), (2, 'Membership'), (3, 'Member Meet-Up'))):
    boxes = ''.join(f'<label><input name="types" type="checkbox" value="{v}"/> {t}</label>' for v, t in types)
    return f'<main>{boxes}<ul aria-labelledby="events">{"".join(days)}</ul></main>'


def _detail(heading, text, extra=''):
    return f'<main>{extra}<div class="wysiwyg"><h2>{heading}</h2><p>{text}</p></div></main>'


def _run(pages):
    scraper = LucasMuseumScraper()
    fetched = []

    def fetch(url, retry=3):
        fetched.append(url)
        return pages.get(url)
    scraper.fetch_page = fetch
    return scraper.scrape(), fetched


FLAHERTY = _detail('Robert Flaherty Theater: Documentaries', 'Films that explore the creative process, from early art to digital cinema.')


@pytest.mark.unit
def test_film_program_titles_times_and_one_intro_fetch_per_theater(mock_geocoding_service):
    one, two = _open_day(3), _open_day(20)
    listing = _listing(
        _day(_heading(one), _card('flaherty-a', 'Robert Flaherty Theater: Monday Film Program')),
        _day(_heading(two), _card('flaherty-b', 'Robert Flaherty Theater: Friday Film Program', hours='10:15 AM - 9:00 PM')))
    events, fetched = _run({EVENTS: listing, f'{EVENTS}/flaherty-a': FLAHERTY})
    first, second = events
    assert first.title == second.title == 'Robert Flaherty Theater: Documentaries'
    assert (first.event_date, first.end_date) == (one.replace(hour=10, minute=15), one.replace(hour=17))
    assert second.end_date == two.replace(hour=21)
    assert first.description.startswith('Films that explore')
    assert first.url == f'{EVENTS}/flaherty-a' and first.image_url.startswith('https://lucasmuseum.org/media/')
    assert (first.category, first.region, first.price_note, first.is_free) == ('Film', 'beyond', '', False)
    assert first.venue_name == 'Lucas Museum of Narrative Art'
    assert f'{EVENTS}/flaherty-b' not in fetched
    assert not [u for u in fetched if 'types=' in u]  # film and member types aren't queried


@pytest.mark.unit
def test_new_program_types_are_read_and_member_events_dropped(mock_geocoding_service):
    day = _open_day(5)
    everything = _listing(
        _day(_heading(day), _card('mixer', 'Mixer', 'Member Meet-Up'), _card('talk', 'Artist Talk', 'Talks')),
        types=((1, FILM), (3, 'Member Meet-Up'), (4, 'Talks')))
    talks = _listing(_day(_heading(day), _card('talk', 'Artist Talk', 'Talks', '7:00 PM - 8:30 PM'),
                          _card('preview', 'Preview', 'Talks')))
    events, fetched = _run({
        EVENTS: everything, f'{EVENTS}?types=4&page=1': talks,
        f'{EVENTS}/talk': _detail('About', 'A conversation about murals with two Los Angeles painters.'),
        f'{EVENTS}/preview': _detail('About', 'See it first.', extra='<b>Membership Level: Alliance</b>'),
    })
    assert [e.title for e in events if e.event_date.hour == 19] == ['Artist Talk']
    assert {e.title for e in events} == {'Artist Talk'}
    assert f'{EVENTS}?types=3&page=1' not in fetched


@pytest.mark.unit
def _announcement():
    return ('<meta property="og:image" content="https://lucasmuseum.org/media/show.png"/><main><div class="wysiwyg"><p>'
            '<strong>Exhibitions include:</strong><br/><br/><strong>Architecture </strong>– the innovative designs</p>'
            '<p><strong>Cinema </strong>– a selection of props<br/><br/><strong>Comics • Graphic Stories</strong> – a showcase<br/><br/>'
            '<strong>About the Collection</strong><br/>George Lucas has been collecting.</p></div></main>')


def test_inaugural_exhibitions_are_two_open_ended_shows(mock_geocoding_service):
    events, _ = _run({LucasMuseumScraper.EXHIBITIONS_URL: _announcement()})
    assert [e.title for e in events] == ['Inaugural Exhibitions', 'Star Wars in Motion']
    assert events[0].description.endswith('galleries: Architecture, Comics • Graphic Stories.')
    assert events[0].image_url == 'https://lucasmuseum.org/media/show.png'
    assert [e.url for e in events] == [LucasMuseumScraper.EXHIBITIONS_URL, LucasMuseumScraper.STAR_WARS_URL]
    for e in events:
        assert e.is_exhibition and e.is_open_ended and not e.is_permanent
        assert (e.event_date, e.category, e.region) == (datetime(2026, 9, 22), 'Art', 'beyond')


def test_inaugural_exhibitions_are_dropped_after_a_year(mock_geocoding_service):
    import src.scrapers.lucas_museum as module
    with patch.object(module, 'OPENED', datetime.now() - timedelta(days=366)):
        assert _run({LucasMuseumScraper.EXHIBITIONS_URL: _announcement()})[0] == []


def test_new_cards_replace_the_old_permanent_ones(mock_geocoding_service, tmp_path):
    from src.data.database import Database
    from src.data.models import Event
    db = Database(str(tmp_path / 'events.db'))
    base = LucasMuseumScraper.EXHIBITIONS_URL
    events, _ = _run({base: _announcement()})
    for title, url in (('Architecture', f'{base}#architecture'), ('Star Wars in Motion', LucasMuseumScraper.STAR_WARS_URL)):
        db.insert_event(Event(title=title, url=url, source=events[0].source, venue_name=events[0].venue_name,
                              event_date=datetime(2020, 1, 1), end_date=datetime(2050, 1, 1), category='Art', region='beyond'))
    for _ in range(2):  # and a second night changes nothing
        kept = {db.insert_event(e)[0] for e in events}
        db.prune_stale_events(events[0].source, kept)
        shown = db.search_events(region='beyond', exhibitions='open')
        assert sorted(e.title for e in shown) == ['Inaugural Exhibitions', 'Star Wars in Motion']
        assert all(e.is_open_ended and e.event_date.year == 2026 for e in shown)



@pytest.mark.unit
def test_day_headings_and_holidays():
    today = date(2026, 12, 28)
    assert heading_day('Today', today) == today
    assert heading_day('Tomorrow', today) == date(2026, 12, 29)
    assert heading_day('Wed, Dec 30', today) == date(2026, 12, 30)
    assert heading_day('Fri, Jan 1', today) == date(2027, 1, 1)
    assert heading_day('Sometime', today) is None
    closed = [date(2026, 11, 26), date(2026, 12, 25), date(2026, 12, 31), date(2027, 1, 1)]
    assert all(map(is_holiday_closure, closed))
    assert not is_holiday_closure(date(2026, 11, 19)) and not is_holiday_closure(date(2027, 1, 2))


@pytest.mark.unit
def test_film_program_is_dropped_on_a_holiday(mock_geocoding_service, monkeypatch):
    monkeypatch.setattr('src.scrapers.lucas_museum.is_holiday_closure', lambda day: True)
    events, _ = _run({EVENTS: _listing(_day(_heading(future(3)), _card('f', 'Robert Flaherty Theater: Monday Film Program')))})
    assert events == []


@pytest.mark.unit
def test_unreachable_or_unrecognised_site_yields_nothing(mock_geocoding_service):
    assert _run({})[0] == []
    blank = '<html><body>Just a moment...</body></html>'
    assert _run({EVENTS: blank, LucasMuseumScraper.EXHIBITIONS_URL: blank})[0] == []
