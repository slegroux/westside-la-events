"""
Meetup Apollo-state parsing tolerates null nested objects (offline).

Meetup sends ``"featuredEventPhoto": null`` (and null ``rsvps``/``group``) for
some events; ``.get(key, {})`` returns that None, and the event was lost to
"'NoneType' object has no attribute 'get'".
"""
from src.scrapers.meetup import MeetupScraper


def _state():
    return {
        'Venue:1': {
            '__typename': 'Venue', 'name': 'The Victorian',
            'address': '2640 Main St', 'city': 'Santa Monica', 'state': 'CA', 'zip': '90405',
        },
    }


def test_event_with_null_photo_rsvps_and_group_still_parses(mock_geocoding_service):
    event_data = {
        'title': 'Europeans Mingle Mixer',
        'description': 'Drinks by the beach',
        'eventUrl': 'https://www.meetup.com/x/events/1/',
        'dateTime': '2099-01-14T19:00:00-08:00',
        'venue': {'__ref': 'Venue:1'},
        'featuredEventPhoto': None,
        'rsvps': None,
        'group': None,
        'feeSettings': None,
    }
    event = MeetupScraper()._parse_event_from_apollo(event_data, _state())
    assert event is not None
    assert event.venue_name == 'The Victorian'
    assert not event.image_url


def test_null_venue_fields_and_title_do_not_raise(mock_geocoding_service):
    state = {'Venue:2': {'__typename': 'Venue', 'name': None, 'address': '2640 Main St',
                         'city': 'Santa Monica', 'state': None, 'zip': None}}
    scraper = MeetupScraper()
    assert scraper._parse_event_from_apollo({'title': None}, state) is None
    event = scraper._parse_event_from_apollo({
        'title': 'Beach Cleanup', 'description': None, 'eventUrl': None,
        'dateTime': '2099-01-14T09:00:00-08:00', 'venue': {'__ref': 'Venue:2'},
    }, state)
    assert event is not None
    assert event.address == '2640 Main St, Santa Monica, CA'
