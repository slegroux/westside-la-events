"""Unit tests for the Teragram Ballroom scraper (TicketWeb cards, offline)."""
from datetime import timedelta

import pytest

from src.scrapers.teragram_ballroom import TeragramBallroomScraper
from src.scrapers.yearless import la_now


def _day(days):
    return (la_now() + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)


def _card(slug, name, when, doors='7:00pm', attractions='', age='All Ages Admitted', button='Tickets'):
    date_text = f"{when.strftime('%a')}, {when.strftime('%B')} {when.day}"  # "Fri, December 4"
    attr = f'<div class="tw-attractions">{attractions}</div>' if attractions else ''
    time_html = (f'<span class="tw-event-time-complete">Doors: <span class="tw-event-time">{doors}</span></span>'
                 if doors else '')
    return f'''
    <div class="tw-section"><div class="row">
      <div class="five columns"><div class="tw-image"><a href="https://tm.example/{slug}"><img class="event-img" src="https://img.example/{slug}.jpg"></a></div></div>
      <div class="twelve columns">
        <div class="tw-name">{name}</div>{attr}
        <div class="tw-date-time"><span class="tw-event-date-complete"><span class="tw-event-date">{date_text}</span></span>{time_html}</div>
        <div class="tw-age-restriction">{age}</div>
      </div></div>
      <div class="row"><div class="tw-info-price-buy-tix">
        <a target="_blank" href="https://tm.example/{slug}" class="button button-primary tw-buy-tix-btn">{button}</a>
        <a href="https://teragramballroom.com/tm-event/{slug}/" class="button tw-more-info-btn">More Info</a>
      </div></div>
    </div>'''


def _run(cards):
    scraper = TeragramBallroomScraper()
    html = f'<html><body><div class="tw-plugin-upcoming-event-list">{"".join(cards)}</div></body></html>'
    scraper.fetch_page = lambda url, retry=3: html
    return scraper.scrape()


@pytest.mark.unit
def test_parses_card_with_doors_time(mock_geocoding_service):
    when = _day(6)
    events = _run([_card('alisons-halo', 'Pretty But Wicked Presents: Alison&#8217;s Halo', when,
                         attractions='w/ <span>Seko</span>, <span>The Meeting Places</span>')])
    assert len(events) == 1
    e = events[0]
    assert e.title == 'Pretty But Wicked Presents: Alison’s Halo'
    assert e.event_date == when.replace(hour=19) and e.event_date.tzinfo is None
    assert e.description == 'w/ Seko, The Meeting Places. Doors 7:00pm. All Ages Admitted'
    assert e.url == 'https://teragramballroom.com/tm-event/alisons-halo/'
    assert e.image_url == 'https://img.example/alisons-halo.jpg'
    assert e.category == 'Music' and e.price is None and e.price_note == ''
    assert e.venue_name == 'Teragram Ballroom'
    # Downtown LA is outside the Westside box: the beyond tab.
    assert e.region == 'beyond'


@pytest.mark.unit
def test_sold_out_button_sets_note(mock_geocoding_service):
    events = _run([_card('sold', 'Sold Show', _day(4), button='sold out')])
    assert events[0].price is None and events[0].price_note == 'Sold out'


@pytest.mark.unit
def test_skips_past_undated_and_timeless_cards(mock_geocoding_service):
    events = _run([
        _card('past', 'Old Show', _day(-4)),  # reads as next year, >10 months away
        _card('notime', 'No Doors Time', _day(5), doors=''),
        _card('ok', 'Kept Show', _day(3), doors='6:30pm'),
    ])
    assert [e.title for e in events] == ['Kept Show']
    assert events[0].event_date.hour == 18 and events[0].event_date.minute == 30


@pytest.mark.unit
def test_empty_or_unrecognised_page_yields_nothing(mock_geocoding_service):
    scraper = TeragramBallroomScraper()
    scraper.fetch_page = lambda url, retry=3: None
    assert scraper.scrape() == []
    assert _run([]) == []
