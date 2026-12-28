"""
Tests for event deduplication utilities.
"""
import pytest
from datetime import datetime, timedelta

from src.data.models import Event
from src.utils.deduplication import (
    calculate_similarity,
    normalize_title,
    normalize_venue,
    events_are_duplicates,
    find_duplicate,
    merge_event_data
)


class TestCalculateSimilarity:
    """Tests for string similarity calculation."""

    def test_identical_strings(self):
        """Identical strings should have 100% similarity."""
        assert calculate_similarity("Hello World", "Hello World") == 1.0

    def test_case_insensitive(self):
        """Similarity should be case-insensitive."""
        assert calculate_similarity("Hello World", "hello world") == 1.0

    def test_completely_different(self):
        """Completely different strings should have low similarity."""
        similarity = calculate_similarity("abc", "xyz")
        assert similarity < 0.3

    def test_empty_strings(self):
        """Empty strings should return 0.0."""
        assert calculate_similarity("", "") == 0.0
        assert calculate_similarity("hello", "") == 0.0
        assert calculate_similarity("", "hello") == 0.0


class TestNormalizeTitle:
    """Tests for title normalization."""

    def test_removes_quotes(self):
        """Should remove various quote types."""
        assert normalize_title("'Paranormal Activity'") == "paranormal activity"
        assert normalize_title('"The Event"') == "the event"
        assert normalize_title("'Opening Night'") == "opening night"

    def test_normalizes_whitespace(self):
        """Should normalize multiple spaces."""
        assert normalize_title("Hello    World") == "hello world"
        assert normalize_title("  Event  ") == "event"

    def test_removes_special_chars(self):
        """Should remove special characters."""
        assert normalize_title("Event @ Venue") == "event venue"
        assert normalize_title("Music & Arts") == "music arts"

    def test_lowercase_conversion(self):
        """Should convert to lowercase."""
        assert normalize_title("TAME IMPALA") == "tame impala"

    def test_empty_string(self):
        """Should handle empty strings."""
        assert normalize_title("") == ""
        assert normalize_title(None) == ""


class TestNormalizeVenue:
    """Tests for venue normalization."""

    def test_removes_location_suffix(self):
        """Should remove location suffixes."""
        assert normalize_venue("Kia Forum - Los Angeles") == "kia forum"
        assert normalize_venue("Venue Los Angeles") == "venue"
        assert normalize_venue("Place LA") == "place"

    def test_removes_venue_type(self):
        """Should remove venue type suffixes."""
        assert normalize_venue("Ahmanson Theatre") == "ahmanson"
        assert normalize_venue("LACMA Museum") == "lacma"
        assert normalize_venue("Arts Center") == "arts"

    def test_normalizes_whitespace(self):
        """Should normalize whitespace."""
        assert normalize_venue("  Center  Theatre  Group  ") == "center theatre group"

    def test_empty_string(self):
        """Should handle empty strings."""
        assert normalize_venue("") == ""
        assert normalize_venue(None) == ""


class TestEventsAreDuplicates:
    """Tests for duplicate detection logic."""

    def test_same_title_and_date(self):
        """Events with identical titles and same date should be duplicates."""
        event1 = Event(
            title="Tame Impala",
            venue_name="Kia Forum",
            event_date=datetime(2025, 11, 12),
            source="KCRW"
        )
        event2 = Event(
            title="Tame Impala",
            venue_name="Kia Forum",
            event_date=datetime(2025, 11, 12),
            source="Discover LA"
        )

        is_dup, scores = events_are_duplicates(event1, event2)
        assert is_dup is True
        assert scores['title_similarity'] >= 0.85

    def test_nearby_unrelated_events_not_geo_merged(self):
        """Different-title events sharing a busy location + hour must NOT merge.

        Regression: a 7pm salon at 1520 2nd St was wrongly merged with a 7pm
        speed-dating night ~85m away because the geo rule ignored the title.
        """
        salon = Event(
            title="Dreams, Darkness, and the Nature of Reality — Dr. Andrew Holecek",
            venue_name="Unlikely Collaborators",
            event_date=datetime(2026, 6, 4, 19, 0),
            source="Unlikely Collaborators",
            latitude=34.0129862, longitude=-118.4952006,
        )
        other = Event(
            title="Speed Dating Santa Monica @ SoCal Vibes Surf Club",
            venue_name="SoCal Vibes Surf Club",
            event_date=datetime(2026, 6, 4, 19, 0),
            source="Visit Santa Monica",
            latitude=34.01331, longitude=-118.49604,
        )
        is_dup, _ = events_are_duplicates(salon, other)
        assert is_dup is False

    def test_nearby_same_event_differently_titled_still_geo_merges(self):
        """Same event at one spot, titled differently across sources, still merges.

        Guards against the title floor being set so high it defeats the geo rule's
        purpose; a clear same-event title overlap (~0.57 here) still merges.
        """
        a = Event(
            title="Book Launch: Jane Doe",
            venue_name="The Annex",
            event_date=datetime(2026, 6, 4, 19, 0),
            source="KCRW",
            latitude=34.0129862, longitude=-118.4952006,
        )
        b = Event(
            title="Jane Doe Book Launch Party",
            venue_name="1520 2nd St",
            event_date=datetime(2026, 6, 4, 19, 30),
            source="Eventbrite",
            latitude=34.01299, longitude=-118.49520,
        )
        is_dup, scores = events_are_duplicates(a, b)
        assert is_dup is True
        assert scores['match_method'] == 'geo_date'

    def test_shared_boilerplate_prefix_does_not_geo_merge(self):
        """Two galleries' receptions at one complex, same hour, are different events.

        Bergamot Station galleries share coordinates; "Opening Reception: X" vs
        "Opening Reception: Y" scored 0.56 on the whole title and merged.
        """
        a = Event(
            title="Opening Reception: Daniel Robinson: 46 to Harmony",
            venue_name="Peter Fetterman Gallery (Bergamot Station A1)",
            event_date=datetime(2026, 12, 5, 15, 0),
            source="Peter Fetterman Gallery",
            latitude=34.0283044, longitude=-118.4676682,
        )
        b = Event(
            title="Opening Reception: Peter Stephens",
            venue_name="N\u00fcart Gallery (Bergamot Station B4)",
            event_date=datetime(2026, 12, 5, 15, 0),
            source="Nuart Gallery",
            latitude=34.0283044, longitude=-118.4676682,
        )
        is_dup, scores = events_are_duplicates(a, b)
        assert is_dup is False
        assert scores['distinct_title_similarity'] < 0.45

    def test_shared_prefix_with_matching_rest_still_geo_merges(self):
        """A shared prefix doesn't block a real cross-source duplicate."""
        a = Event(
            title="Opening Reception: Peter Stephens Song Book",
            venue_name="Nuart Gallery",
            event_date=datetime(2026, 12, 5, 15, 0),
            source="Nuart Gallery",
            latitude=34.0283044, longitude=-118.4676682,
        )
        b = Event(
            title="Opening Reception: Song Book by Peter Stephens",
            venue_name="Bergamot Station Arts Center",
            event_date=datetime(2026, 12, 5, 15, 30),
            source="Bergamot Station Arts Center",
            latitude=34.0283, longitude=-118.46767,
        )
        is_dup, scores = events_are_duplicates(a, b)
        assert is_dup is True
        assert scores['match_method'] == 'geo_date'

    def test_shared_identity_prefix_still_counts(self):
        """A shared performer/series name is identity, not boilerplate."""
        a = Event(
            title="Santa Monica Symphony: Holiday Concert",
            venue_name="Barnum Hall",
            event_date=datetime(2026, 12, 13, 19, 30),
            source="A",
            latitude=34.0128, longitude=-118.4870,
        )
        b = Event(
            title="Santa Monica Symphony presents Messiah",
            venue_name="Barnum Hall",
            event_date=datetime(2026, 12, 13, 19, 30),
            source="B",
            latitude=34.0128, longitude=-118.4870,
        )
        is_dup, scores = events_are_duplicates(a, b)
        assert is_dup is True
        assert scores['match_method'] in ('venue_date', 'geo_date')

    def test_generic_prefix_with_connector_does_not_merge(self):
        """'In Conversation with X' vs '... with Y' are different talks."""
        a = Event(title="In Conversation with Jane Doe", venue_name="Hammer Museum",
                  event_date=datetime(2026, 12, 3, 19, 30), source="A",
                  latitude=34.0597, longitude=-118.4437)
        b = Event(title="In Conversation with John Smith", venue_name="Billy Wilder Theater",
                  event_date=datetime(2026, 12, 3, 19, 30), source="B",
                  latitude=34.0597, longitude=-118.4437)
        is_dup, _ = events_are_duplicates(a, b)
        assert is_dup is False

    def test_similar_title_with_quotes(self):
        """Should detect duplicates despite quote differences."""
        event1 = Event(
            title="'Paranormal Activity' Opening Night",
            venue_name="Center Theatre Group",
            event_date=datetime(2025, 11, 14),
            source="KCRW"
        )
        event2 = Event(
            title="Paranormal Activity (OPENING NIGHT)",
            venue_name="Ahmanson Theatre",
            event_date=datetime(2025, 11, 14),
            source="Discover LA"
        )

        is_dup, scores = events_are_duplicates(event1, event2)
        assert is_dup is True
        assert scores['title_similarity'] >= 0.85

    def test_similar_titles_at_distant_venues_are_not_duplicates(self):
        """Recurring nights share names across venues; coordinates settle it.

        "Wino Wednesdays" at Bodega (Santa Monica) was being merged into
        "Wine Wednesdays" at Caravan Cantina (West LA) -- 93% title match, an
        hour apart, but 6 km away and unrelated.
        """
        bodega = Event(
            title="Wino Wednesdays",
            venue_name="Bodega Wine Bar",
            latitude=34.0186,
            longitude=-118.4913,
            event_date=datetime(2026, 8, 19, 17, 0),
            source="Bodega Wine Bar",
        )
        caravan = Event(
            title="Wine Wednesdays",
            venue_name="Caravan Cantina",
            latitude=33.9584,
            longitude=-118.4165,
            event_date=datetime(2026, 8, 19, 18, 0),
            source="Hotel June",
        )

        is_dup, scores = events_are_duplicates(bodega, caravan)
        assert is_dup is False
        assert scores['geo_distance_km'] > 1.0

    def test_similar_titles_at_the_same_place_still_merge(self):
        """The guard must not block genuine cross-source duplicates."""
        one = Event(
            title="'Paranormal Activity' Opening Night",
            venue_name="Center Theatre Group",
            latitude=34.0564,
            longitude=-118.2489,
            event_date=datetime(2025, 11, 14),
            source="KCRW",
        )
        two = Event(
            title="Paranormal Activity (OPENING NIGHT)",
            venue_name="Ahmanson Theatre",
            latitude=34.0565,
            longitude=-118.2490,
            event_date=datetime(2025, 11, 14),
            source="Discover LA",
        )

        is_dup, _ = events_are_duplicates(one, two)
        assert is_dup is True

    def test_similar_titles_without_coordinates_still_merge(self):
        """With no coordinates, fall back to the original title-match rule."""
        one = Event(
            title="'Paranormal Activity' Opening Night",
            venue_name="Center Theatre Group",
            event_date=datetime(2025, 11, 14),
            source="KCRW",
        )
        two = Event(
            title="Paranormal Activity (OPENING NIGHT)",
            venue_name="Ahmanson Theatre",
            event_date=datetime(2025, 11, 14),
            source="Discover LA",
        )

        is_dup, _ = events_are_duplicates(one, two)
        assert is_dup is True

    def test_same_source_exact_duplicate(self):
        """Same source + exact same title + same venue + same date = duplicate.

        Mirrors a show listed by one source under two URLs (e.g. a venue's own
        page and its Eventbrite link). A matching venue is required so we never
        merge same-titled events when venue info is absent.
        """
        event1 = Event(
            title="Same Event",
            venue_name="Westside Comedy Theater",
            event_date=datetime(2025, 11, 12),
            source="KCRW"
        )
        event2 = Event(
            title="Same Event",
            venue_name="Westside Comedy Theater",
            event_date=datetime(2025, 11, 12),
            source="KCRW"
        )

        is_dup, scores = events_are_duplicates(event1, event2)
        assert is_dup is True
        assert scores['same_source'] is True
        assert scores['match_method'] == 'exact_same_source'

    def test_same_source_different_title_not_duplicate(self):
        """Same source but different titles should not be duplicates."""
        event1 = Event(
            title="Concert A",
            event_date=datetime(2025, 11, 12),
            source="KCRW"
        )
        event2 = Event(
            title="Concert B",
            event_date=datetime(2025, 11, 12),
            source="KCRW"
        )

        is_dup, scores = events_are_duplicates(event1, event2)
        assert is_dup is False
        assert scores['same_source'] is True

    def test_different_dates_not_duplicate(self):
        """Events with same title but different dates should not be duplicates."""
        event1 = Event(
            title="Concert",
            event_date=datetime(2025, 11, 12),
            source="Source1"
        )
        event2 = Event(
            title="Concert",
            event_date=datetime(2025, 11, 15),  # 3 days later
            source="Source2"
        )

        is_dup, scores = events_are_duplicates(event1, event2)
        assert is_dup is False
        assert scores['date_diff_hours'] > 24

    def test_within_date_tolerance(self):
        """Events within date tolerance should be considered."""
        event1 = Event(
            title="Event",
            event_date=datetime(2025, 11, 12, 10, 0),
            source="Source1"
        )
        event2 = Event(
            title="Event",
            event_date=datetime(2025, 11, 12, 20, 0),  # 10 hours later
            source="Source2"
        )

        is_dup, scores = events_are_duplicates(event1, event2)
        assert is_dup is True
        assert scores['date_diff_hours'] <= 24

    def test_similar_title_matching_venue(self):
        """Somewhat similar title + matching venue = duplicate."""
        event1 = Event(
            title="Music Festival 2025",
            venue_name="Hollywood Bowl",
            event_date=datetime(2025, 11, 12),
            source="Source1"
        )
        event2 = Event(
            title="Music Festival",
            venue_name="Hollywood Bowl Los Angeles",
            event_date=datetime(2025, 11, 12),
            source="Source2"
        )

        is_dup, scores = events_are_duplicates(event1, event2)
        assert is_dup is True
        assert scores['title_similarity'] >= 0.7
        assert scores['venue_similarity'] >= 0.8

    def test_same_url_different_source(self):
        """Same URL from different sources should be duplicate."""
        event1 = Event(
            title="Event A",
            event_date=datetime(2025, 11, 12),
            url="https://example.com/event",
            source="Source1"
        )
        event2 = Event(
            title="Event B",
            event_date=datetime(2025, 11, 12),
            url="https://example.com/event",
            source="Source2"
        )

        is_dup, scores = events_are_duplicates(event1, event2)
        assert is_dup is True
        assert scores['same_url'] is True

    def test_completely_different_events(self):
        """Completely different events should not be duplicates."""
        event1 = Event(
            title="Concert at Venue A",
            venue_name="Venue A",
            event_date=datetime(2025, 11, 12),
            source="Source1"
        )
        event2 = Event(
            title="Art Exhibition at Gallery B",
            venue_name="Gallery B",
            event_date=datetime(2025, 11, 12),
            source="Source2"
        )

        is_dup, scores = events_are_duplicates(event1, event2)
        assert is_dup is False


class TestFindDuplicate:
    """Tests for finding duplicates in a list."""

    def test_finds_duplicate_in_list(self):
        """Should find duplicate event in existing list."""
        existing = [
            Event(
                title="Event A",
                event_date=datetime(2025, 11, 10),
                source="Source1"
            ),
            Event(
                title="Tame Impala",
                venue_name="Kia Forum",
                event_date=datetime(2025, 11, 12),
                source="KCRW"
            ),
            Event(
                title="Event C",
                event_date=datetime(2025, 11, 14),
                source="Source1"
            ),
        ]

        new_event = Event(
            title="Tame Impala",
            venue_name="Kia Forum",
            event_date=datetime(2025, 11, 12),
            source="Discover LA"
        )

        result = find_duplicate(new_event, existing)
        assert result is not None
        duplicate, scores = result
        assert duplicate.source == "KCRW"

    def test_no_duplicate_found(self):
        """Should return None when no duplicate exists."""
        existing = [
            Event(
                title="Event A",
                event_date=datetime(2025, 11, 10),
                source="Source1"
            ),
            Event(
                title="Event B",
                event_date=datetime(2025, 11, 12),
                source="Source1"
            ),
        ]

        new_event = Event(
            title="Event C",
            event_date=datetime(2025, 11, 14),
            source="Source2"
        )

        result = find_duplicate(new_event, existing)
        assert result is None

    def test_empty_list(self):
        """Should return None for empty list."""
        new_event = Event(
            title="Event",
            event_date=datetime(2025, 11, 12),
            source="Source1"
        )

        result = find_duplicate(new_event, [])
        assert result is None


class TestMergeEventData:
    """Tests for merging duplicate event data."""

    def test_prefers_primary_source(self):
        """Merged event should keep primary source."""
        primary = Event(
            id=1,
            title="Event",
            source="Primary",
            event_date=datetime(2025, 11, 12)
        )
        secondary = Event(
            id=2,
            title="Event",
            source="Secondary",
            event_date=datetime(2025, 11, 12)
        )

        merged = merge_event_data(primary, secondary)
        assert merged.source == "Primary"
        assert merged.id == 1

    def test_same_source_rescrape_updates_region(self):
        """A source moved to another tab moves its stored events on re-scrape."""
        stored = Event(id=1, title="Show", source="Vibrato Grill Jazz",
                       event_date=datetime(2025, 11, 12), region="beyond")
        rescraped = Event(title="Show", source="Vibrato Grill Jazz",
                          event_date=datetime(2025, 11, 12), region="westside")
        assert merge_event_data(stored, rescraped).region == "westside"

    def test_other_source_does_not_change_region(self):
        """A duplicate from another source keeps the kept source's region."""
        stored = Event(id=1, title="Show", source="Lodge Room",
                       event_date=datetime(2025, 11, 12), region="beyond")
        other = Event(title="Show", source="Resident Advisor",
                      event_date=datetime(2025, 11, 12), region="westside")
        assert merge_event_data(stored, other).region == "beyond"

    def test_fills_missing_fields(self):
        """Should fill missing fields from secondary."""
        primary = Event(
            id=1,
            title="Event",
            venue_name="Venue",
            source="Primary",
            event_date=datetime(2025, 11, 12)
        )
        secondary = Event(
            id=2,
            title="Event",
            venue_name="Venue",
            description="Detailed description",
            image_url="https://example.com/image.jpg",
            source="Secondary",
            event_date=datetime(2025, 11, 12)
        )

        merged = merge_event_data(primary, secondary)
        assert merged.description == "Detailed description"
        assert merged.image_url == "https://example.com/image.jpg"
        assert merged.source == "Primary"

    def test_prefers_longer_description(self):
        """Should prefer longer description."""
        primary = Event(
            id=1,
            title="Event",
            description="Short",
            source="Primary",
            event_date=datetime(2025, 11, 12)
        )
        secondary = Event(
            id=2,
            title="Event",
            description="Much longer and more detailed description",
            source="Secondary",
            event_date=datetime(2025, 11, 12)
        )

        merged = merge_event_data(primary, secondary)
        assert merged.description == "Much longer and more detailed description"

    def test_keeps_primary_non_empty_fields(self):
        """Should not overwrite primary's non-empty fields."""
        primary = Event(
            id=1,
            title="Primary Title",
            venue_name="Primary Venue",
            description="Primary desc",
            source="Primary",
            event_date=datetime(2025, 11, 12)
        )
        secondary = Event(
            id=2,
            title="Secondary Title",
            venue_name="Secondary Venue",
            description="Sec",
            source="Secondary",
            event_date=datetime(2025, 11, 12)
        )

        merged = merge_event_data(primary, secondary)
        assert merged.title == "Primary Title"
        assert merged.venue_name == "Primary Venue"
        assert merged.description == "Primary desc"

    def test_handles_price_and_free(self):
        """Should merge price and is_free fields."""
        primary = Event(
            id=1,
            title="Event",
            source="Primary",
            event_date=datetime(2025, 11, 12),
            is_free=False
        )
        secondary = Event(
            id=2,
            title="Event",
            source="Secondary",
            event_date=datetime(2025, 11, 12),
            price=25.0,
            is_free=True
        )

        merged = merge_event_data(primary, secondary)
        assert merged.price == 25.0
        assert merged.is_free is True  # Takes True from secondary

    def test_sold_out_note_drops_stored_price(self):
        """A re-scrape reporting 'Sold out' without a price clears the old price."""
        primary = Event(id=1, title="Show", source="S",
                        event_date=datetime(2026, 5, 30, 20, 0, 0), price=27.18)
        secondary = Event(id=2, title="Show", source="S",
                          event_date=datetime(2026, 5, 30, 20, 0, 0),
                          price=None, price_note='Sold out')
        merged = merge_event_data(primary, secondary)
        assert merged.price is None
        assert merged.price_note == 'Sold out'

    def test_other_note_keeps_stored_price(self):
        """Any other priceless note still falls back to the stored price."""
        primary = Event(id=1, title="Show", source="S",
                        event_date=datetime(2026, 5, 30, 20, 0, 0), price=27.18)
        secondary = Event(id=2, title="Show", source="S",
                          event_date=datetime(2026, 5, 30, 20, 0, 0),
                          price=None, price_note='Members only')
        assert merge_event_data(primary, secondary).price == 27.18

    def test_prefers_real_time_over_stale_midnight(self):
        """A re-scrape carrying a real start time overwrites a stored midnight."""
        primary = Event(id=1, title="Show", source="S",
                        event_date=datetime(2026, 5, 30, 0, 0, 0))   # midnight / no time
        secondary = Event(id=2, title="Show", source="S",
                          event_date=datetime(2026, 5, 30, 20, 0, 0))  # 8pm
        merged = merge_event_data(primary, secondary)
        assert merged.event_date == datetime(2026, 5, 30, 20, 0, 0)

    def test_keeps_primary_time_over_secondary_midnight(self):
        """A real primary time is NOT clobbered by a secondary midnight."""
        primary = Event(id=1, title="Show", source="S",
                        event_date=datetime(2026, 5, 30, 19, 30, 0))
        secondary = Event(id=2, title="Show", source="S",
                          event_date=datetime(2026, 5, 30, 0, 0, 0))
        merged = merge_event_data(primary, secondary)
        assert merged.event_date == datetime(2026, 5, 30, 19, 30, 0)


def test_rescrape_updates_the_stored_logo():
    def event(source, logo):
        return Event(title='Show', event_date=datetime(2027, 1, 5, 19), source=source, source_logo_url=logo)

    stored = event('Venue', '/static/logos/old.png')
    assert merge_event_data(stored, event('Venue', '/static/logos/new.png')).source_logo_url == '/static/logos/new.png'
    assert merge_event_data(stored, event('Venue', '')).source_logo_url == '/static/logos/old.png'
    assert merge_event_data(stored, event('Other', '/static/logos/other.png')).source_logo_url == '/static/logos/old.png'
