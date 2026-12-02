"""
Unit tests for the Westfield Century City scraper (server-rendered Next.js cards).

Offline: fetch_page is replaced with a hand-built list page whose cards carry
``<time datetime>`` UTC instants, built from LA-local times with zoneinfo.
"""
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from src.scrapers.westfield_century_city import WestfieldCenturyCityScraper
from src.scrapers.weekly import la_now

LA = ZoneInfo('America/Los_Angeles')


def _iso(dt):
    return dt.replace(tzinfo=LA).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')


def _day(days, hour=12):
    return (la_now() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)


def _card(store, title, start, end, slug='x'):
    return (
        '<li class="EventsCampaignsList_card__abc">'
        f'<a class="EventsCampaignsList_cardLink__x" href="/en/united-states/centurycity/events/{slug}/1">'
        '<span class="EventsCampaignsList_imageWrapper__x"><img src="https://assets.example/a.jpg?w=3840&q=75"/></span>'
        '<span class="EventsCampaignsList_content__x">'
        + (f'<span class="EventsCampaignsList_category__x">{store}</span>' if store else '')
        + f'<span class="EventsCampaignsList_name__x">{title}</span>'
        '<span class="EventsCampaignsList_dates__x">'
        f'<time datetime="{_iso(start)}">a</time> — <time datetime="{_iso(end)}">b</time>'
        '</span></span></a></li>'
    )


def _run(*cards, html=None):
    s = WestfieldCenturyCityScraper()
    s.fetch_page = lambda url, retry=3: html if html is not None else f'<ul>{"".join(cards)}</ul>'
    return s.scrape()


@pytest.mark.unit
def test_single_day_keeps_its_la_clock_and_a_run_is_date_only():
    night = _day(9, hour=21)
    run_start, run_end = _day(-4), _day(10, hour=20)
    events = _run(
        _card('Eataly', 'Notte Italiana: Holidays in Eataly', night, night.replace(hour=23, minute=59), 'notte'),
        _card('', 'Holiday Performances & Snowfall', run_start, run_end, 'snow'),
    )
    by_title = {e.title: e for e in events}
    notte = by_title['Notte Italiana: Holidays in Eataly']
    assert (notte.event_date, notte.end_date) == (night, night.replace(hour=23, minute=59))
    assert notte.description == 'At Eataly, Westfield Century City.'
    assert notte.url == 'https://www.westfield.com/en/united-states/centurycity/events/notte/1'
    assert notte.image_url == 'https://assets.example/a.jpg?w=640&q=75'
    snow = by_title['Holiday Performances & Snowfall']
    assert snow.event_date == run_start.replace(hour=0)
    assert snow.end_date == run_end.replace(hour=23, minute=59)
    assert snow.region == 'westside'
    assert (snow.latitude, snow.longitude) == (34.0586, -118.4178)


@pytest.mark.unit
def test_store_marketing_is_dropped_but_store_activities_and_centre_events_stay():
    a, b = _day(3), _day(4)
    events = _run(
        _card('Dr. Martens', "Dr. Martens' Grand Re-opening Celebration", a, b, 'dm'),
        _card('Ralph Lauren', 'Ralph Lauren Holiday Shopping Experience', a, b, 'rl'),
        _card('Fabletics', 'Fabletics Toy Drive!', a, b, 'fab'),
        _card('DRM-LND', 'After-School DIY Arts & Crafts at DRM-LND', a, b, 'drm'),
        _card('', "Santa's North Pole Adventure Tickets", a, b, 'santa'),
        _card('Community', 'Community Blood Drive', a, b, 'blood'),
    )
    assert sorted(e.title for e in events) == [
        "After-School DIY Arts & Crafts at DRM-LND", 'Community Blood Drive',
        "Santa's North Pole Adventure Tickets"]


@pytest.mark.unit
def test_runs_over_four_months_and_ended_events_are_dropped():
    events = _run(
        _card('', 'Year-round holiday snow', _day(-5), _day(200), 'long'),
        _card('', 'Past snow show', _day(-20), _day(-2), 'past'),
        _card('', 'Past evening', _day(-1, hour=9), _day(-1, hour=10), 'evening'),
    )
    assert events == []


@pytest.mark.unit
def test_empty_and_unrecognised_pages_return_nothing():
    assert _run(html='<html><body>Events</body></html>') == []
    assert _run(html='') == []
