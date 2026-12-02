"""
Every fixed-venue scraper lists on the tab its venue belongs to.

The Westside tab shows events whose region is 'westside'; a scraper's REGION
decides that. For each registered scraper that declares its venue's
coordinates, the venue must pass the Westside location check exactly when the
scraper is on the Westside tab. Offline: no fetching, no geocoding.
"""
import pytest

from src.scrapers.registry import SCRAPER_MAP
from src.utils.geo_filter import validate_event_location

LAT_NAMES = ('VENUE_LAT', 'LAT', 'LATITUDE', 'VENUE_LATITUDE')
LNG_NAMES = ('VENUE_LNG', 'LNG', 'LON', 'LONGITUDE', 'VENUE_LON', 'VENUE_LONGITUDE')
ADDRESS_NAMES = ('VENUE_ADDRESS', 'ADDRESS')

# Venues inside the coverage box that are deliberately on the Beyond tab.
BEYOND_BY_CHOICE = {
    'world_stage': 'Leimert Park (South LA): inside the box east of La Brea, not the Westside',
}


def _first(cls, names, kind):
    for name in names:
        value = getattr(cls, name, None)
        if isinstance(value, kind):
            return value
    return None


def _fixed_venue_scrapers():
    for key, cls in sorted(SCRAPER_MAP.items()):
        lat = _first(cls, LAT_NAMES, float)
        lng = _first(cls, LNG_NAMES, float)
        if lat is not None and lng is not None:
            yield key, cls, lat, lng


FIXED = list(_fixed_venue_scrapers())


def test_finds_the_fixed_venue_scrapers():
    # Guards the attribute-name lookup: if scrapers rename their constants,
    # this test would otherwise pass while checking nothing.
    assert len(FIXED) >= 80


@pytest.mark.parametrize('key,cls,lat,lng', FIXED, ids=[f[0] for f in FIXED])
def test_region_matches_venue_location(key, cls, lat, lng):
    is_westside, reason = validate_event_location(
        latitude=lat, longitude=lng,
        address=_first(cls, ADDRESS_NAMES, str),
        venue_name=getattr(cls, 'VENUE_NAME', None),
    )
    region = getattr(cls, 'REGION', 'westside') or 'westside'
    if key in BEYOND_BY_CHOICE:
        assert region == 'beyond', BEYOND_BY_CHOICE[key]
        return
    expected = 'westside' if is_westside else 'beyond'
    assert region == expected, (
        f"{key} is on the {region} tab but its venue ({lat}, {lng}) checks as "
        f"{expected} ({reason}); set REGION accordingly or list it in BEYOND_BY_CHOICE"
    )
