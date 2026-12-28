"""
Configuration settings for the LA Events Aggregator.
Loads settings from environment variables or uses defaults.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Project root directory
BASE_DIR = Path(__file__).parent

# Google Maps API Keys
GOOGLE_MAPS_API_KEY = os.getenv('GOOGLE_MAPS_API_KEY', '')
GOOGLE_GEOCODING_API_KEY = os.getenv('GOOGLE_GEOCODING_API_KEY', '')

# Event Platform API Keys
EVENTBRITE_API_TOKEN = os.getenv('EVENTBRITE_API_TOKEN', '')
MEETUP_API_KEY = os.getenv('MEETUP_API_KEY', '')
FACEBOOK_ACCESS_TOKEN = os.getenv('FACEBOOK_ACCESS_TOKEN', '')

# Database Configuration
DATABASE_PATH = os.getenv('DATABASE_PATH', 'data/events.db')
ANALYTICS_DB_PATH = os.getenv('ANALYTICS_DB_PATH', 'data/analytics.db')
# When set, the web app serves DATABASE_PATH from a local copy in this directory
# instead of opening it in place. Production sets it because DATABASE_PATH is on
# a GCSFuse mount, where SQLite is slow and opening it writes the file back to
# the bucket. See src/data/db_mirror.py.
DB_CACHE_DIR = os.getenv('DB_CACHE_DIR', '')
DB_REFRESH_SECONDS = float(os.getenv('DB_REFRESH_SECONDS', '60'))

# Scraper Configuration
SCRAPER_CONFIG = {
    'user_agent': os.getenv(
        'SCRAPER_USER_AGENT',
        'Mozilla/5.0 (compatible; LAEventsBot/1.0)'
    ),
    'delay_seconds': int(os.getenv('SCRAPER_DELAY_SECONDS', '1')),
    'timeout_seconds': int(os.getenv('SCRAPER_TIMEOUT_SECONDS', '30')),
}

# Scheduler Configuration
SCRAPER_SCHEDULE = os.getenv('SCRAPER_SCHEDULE', '0 3 * * *')  # Daily at 3 AM

# Logging Configuration
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
LOG_FILE = os.getenv('LOG_FILE', 'logs/app.log')

# Web Server Configuration
HOST = os.getenv('HOST', '0.0.0.0')
PORT = int(os.getenv('PORT', '8000'))
DEBUG = os.getenv('DEBUG', 'False').lower() == 'true'

# Session Configuration
# In production, set this to a strong random key via environment variable
SESSION_SECRET_KEY = os.getenv('SESSION_SECRET_KEY', 'dev-secret-key-change-in-production')

# Admin authentication for analytics routes (HTTP Basic Auth).
# Keep disabled by default for now; set ENABLE_ADMIN_AUTH=true to enforce.
ENABLE_ADMIN_AUTH = os.getenv('ENABLE_ADMIN_AUTH', 'False').lower() == 'true'
ADMIN_USERNAME = os.getenv('ADMIN_USERNAME', '').strip()
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', '').strip()

# Analytics Configuration
ENABLE_ANALYTICS = os.getenv('ENABLE_ANALYTICS', 'True').lower() == 'true'

# Public origin, used for canonical/og URLs, robots.txt and the sitemap.
SITE_URL = os.getenv('SITE_URL', 'https://westside-events-406046958598.us-west1.run.app').rstrip('/')
ANALYTICS_RETENTION_DAYS = int(os.getenv('ANALYTICS_RETENTION_DAYS', '365'))  # Keep data for 1 year
# Seconds between batched analytics writes; 0 writes on every request. The
# database is on the GCSFuse mount, where each commit is slow and GCS throttles
# rapid rewrites of one object, so tracking is queued off the request path.
# 0 or less means write synchronously.
try:
    ANALYTICS_FLUSH_SECONDS = float(os.getenv('ANALYTICS_FLUSH_SECONDS') or '10')
except ValueError:
    ANALYTICS_FLUSH_SECONDS = 10.0

# Westside LA Geographic Bounds
# Approximate boundaries for filtering events
# Includes: Santa Monica, Venice, Westwood, Brentwood, Pacific Palisades, Malibu
#           West LA, Culver City, Marina del Rey, Playa Vista, Mar Vista
#           Inglewood (SoFi Stadium, Intuit Dome, Kia Forum)
# Excludes: Downtown LA, Echo Park, Silver Lake, Koreatown, Hollywood
WESTSIDE_BOUNDS = {
    'min_lat': 33.90,   # South boundary (includes Inglewood and El Segundo venues)
    'max_lat': 34.15,   # North boundary (Santa Monica Mountains, includes Malibu)
    'min_lng': -118.75, # West boundary (Pacific coast, includes Malibu)
    'max_lng': -118.33  # East boundary (west of La Cienega, excludes Downtown/Echo Park)
}

# Enable geographic filtering by default
ENABLE_GEOGRAPHIC_FILTERING = os.getenv('ENABLE_GEOGRAPHIC_FILTERING', 'True').lower() == 'true'

# Westside LA Center (for map default)
MAP_CENTER = {
    'lat': 34.0522,
    'lng': -118.4437
}

# Event Categories
CATEGORIES = [
    'Music',
    'Art',
    'Food & Drink',
    'Sports',
    'Family',
    'Theater',
    'Comedy',
    'Film',
    'Nightlife',
    'Wellness',
    'Community',
    'Education',
    'Tech',
    'Other'
]

# Event Sources Configuration
EVENT_SOURCES = {
    'santa_monica': {
        'name': 'Santa Monica',
        'url': 'https://www.santamonica.gov/events',
        'enabled': True,  # Re-enabled 2026-11-29 for one try from Cloud Run: from a dev machine the site serves only its Imperva challenge. Stops at the first challenge page; disable again if production gets 0 events
        'uses_api': False,
        'note': 'City of Santa Monica calendar (library programs, Annenberg Community Beach House, city programs). HTML cards paged via ?pagenum=N; start time comes from the card link stamp, venue from a capped number of detail pages (the site rate-limits with an interstitial, so we stop at the first one). Offline-tested and the grid parser was verified live on 3 pages, but after ~15 dev requests the site served its challenge page for 25+ min, so it is disabled until it is checked from the production IP. Replaces the dead smgov.net/events URL, now a permit page'
    },
    'santamonica_events': {
        'name': 'Visit Santa Monica',
        'url': 'https://www.santamonica.com/events/',
        'enabled': True,
        'uses_api': False,
        'note': 'Official Visit Santa Monica events calendar'
    },
    'arcana_books': {
        'name': 'Arcana Books',
        'url': 'https://www.arcanabooks.com/blog/?cat=events',
        'enabled': True,
        'uses_api': False,
        'note': 'Arcana: Books on the Arts event announcements'
    },
    'village_well': {
        'name': 'Village Well Books & Coffee',
        'url': 'https://villagewell.com/calendar',
        'enabled': True,
        'uses_api': True,
        'note': 'Culver City bookstore/cafe events via the Bookmanager events API (SAN 9916539)'
    },
    'lacounty_library': {
        'name': 'LA County Library',
        'url': 'https://visit.lacountylibrary.org/events',
        'enabled': True,
        'uses_api': True,
        'note': 'Programs at the West Hollywood, Culver City, Malibu, Topanga, Lennox and View Park branches via the calendar page\'s own Communico JSON endpoint (eeventcaldata, no key)'
    },
    'beverly_hills_city': {
        'name': 'City of Beverly Hills',
        'url': 'https://www.beverlyhills.org/calendar.aspx',
        'enabled': True,
        'uses_api': True,
        'note': 'City events (Greystone, farmers market) and Beverly Hills Public Library programs from the CivicPlus iCal feeds (categories 14 and 25)'
    },
    'inglewood_city': {
        'name': 'City of Inglewood',
        'url': 'https://www.cityofinglewood.org/calendar.aspx',
        'enabled': True,
        'uses_api': True,
        'note': 'City and Inglewood Public Libraries events from the CivicPlus iCal feed (category 23); closures dropped, all-day program entries folded into one span'
    },
    'malibu_city': {
        'name': 'City of Malibu',
        'url': 'https://www.malibucity.org/calendar.aspx',
        'enabled': True,
        'uses_api': True,
        'note': 'City special events only from the CivicPlus iCal feed (category 43); recreation classes (category 28) are not read'
    },
    'timeout': {
        'name': 'Timeout LA',
        'url': 'https://www.timeout.com/los-angeles/things-to-do/things-to-do-in-los-angeles-today',
        'enabled': True
    },
    'kcrw': {
        'name': 'KCRW',
        'url': 'https://www.kcrw.com/events',
        'enabled': True
    },
    'laist': {
        'name': 'LAist',
        'url': 'https://laist.com/events',
        'enabled': True,
        'uses_api': False,
        'note': 'LAist events at The Crawford Family Forum and other venues'
    },
    'discover_la': {
        'name': 'Discover LA',
        'url': 'https://www.discoverlosangeles.com/events',
        'enabled': True
    },
    'ucla': {
        'name': 'UCLA',
        'url': 'https://events.ucla.edu',
        'enabled': False,  # Disabled 2026-06-04: events.ucla.edu is ~140 mostly-internal
        # campus-admin items ("End-of-Term Grading", "Career Center Drop-Ins") that also
        # misgeocode (bare "Los Angeles, CA 90095" -> downtown -> filtered out). Public UCLA
        # culture is already covered by hammer / fowler_museum / ucla_botanical / ucla_design.
        # Re-enable only with per-event geocoding + a public/cultural quality filter.
    },
    'ucla_design': {
        'name': 'UCLA Design Media Arts',
        'url': 'https://www.design.ucla.edu/events',
        'enabled': True,
        'uses_api': False,
        'note': 'UCLA Design Media Arts exhibitions, lectures, and events (Broad Art Center, Westwood)'
    },
    'hammer': {
        'name': 'Hammer Museum',
        'url': 'https://hammer.ucla.edu/events',
        'enabled': True
    },
    'wende_museum': {
        'name': 'Wende Museum',
        'url': 'https://wendemuseum.org/programs',
        'enabled': True,
        'uses_api': True,
        'note': 'Wende Museum (Culver City) films, talks, workshops, community programs; The Events Calendar REST API via the shared tribe_events parser'
    },
    'molaa': {
        'name': 'MOLAA',
        'url': 'https://molaa.org/events',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': 'Museum of Latin American Art (Long Beach) tours, workshops, community days; Squarespace events collection JSON via the shared squarespace_events parser'
    },
    'lbma': {
        'name': 'Long Beach Museum of Art',
        'url': 'https://www.lbma.org/events/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Long Beach Museum of Art (Ocean and Downtown campuses) tours and family programs; Craft CMS event cards plus each detail page for description and price'
    },
    'kidspace': {
        'name': 'Kidspace Museum',
        'url': 'https://kidspacemuseum.org/calendar/',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': "Kidspace Children's Museum (Pasadena) family programs and free days; The Events Calendar REST API via the shared tribe_events parser, closure notices dropped"
    },
    'griffith_observatory': {
        'name': 'Griffith Observatory',
        'url': 'https://griffithobservatory.lacity.gov/events/',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': 'Griffith Observatory star parties, solstice and sunset programs; The Events Calendar REST API via the shared tribe_events parser, donor functions dropped'
    },
    'columbia_space_center': {
        'name': 'Columbia Memorial Space Center',
        'url': 'https://www.columbiaspacescience.org/calendar',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': 'Columbia Memorial Space Center (Downey) STEM programs and family nights; Squarespace events collection JSON via the shared squarespace_events parser, "Closed" days dropped'
    },
    'ucla_music': {
        'name': 'UCLA School of Music',
        'url': 'https://schoolofmusic.ucla.edu/events/',
        'enabled': True,
        'uses_api': True,
        'note': 'Free public concerts at the UCLA Herb Alpert School of Music (Westwood); Events Calendar REST API via the shared tribe_events parser, masterclasses and non-public items dropped'
    },
    'cap_ucla': {
        'name': 'CAP UCLA',
        'url': 'https://cap.ucla.edu/calendar',
        'enabled': True,
        'uses_api': False,
        'note': 'Center for the Art of Performance at UCLA (Royce Hall, The Nimoy; Westwood) music, dance, theater; HTML calendar, per-venue coordinates, K-12 matinees dropped'
    },
    'lacma': {
        'name': 'LACMA',
        'url': 'https://www.lacma.org/events',
        'enabled': True
    },
    'ucla_film_archive': {
        'name': 'UCLA Film & Television Archive',
        'url': 'https://www.cinema.ucla.edu/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Repertory screenings at the Billy Wilder Theater (Westwood). The list loads client-side, so the rendered listing pages are parsed (Playwright) and each event page supplies venue, price and description'
    },
    'redcat': {
        'name': 'REDCAT',
        'url': 'https://redcat.org/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'CalArts experimental theater, dance, music and film (Disney Hall complex, downtown). Drupal HTML with no JSON-LD or iCal: performances are expanded from each event page\'s stated DATE and TIME rows. Outside the Westside box, shown in the beyond tab'
    },
    'academy_museum': {
        'name': 'Academy Museum',
        'url': 'https://www.academymuseum.org/en/calendar',
        'enabled': True,
        'uses_api': False,
        'note': 'Academy Museum of Motion Pictures (Miracle Mile) screenings and programs, read from the Next.js flight payload embedded in the calendar page. Date-only (showtimes load client-side); date-range programs are skipped. Fragile: returns nothing if the payload shape changes'
    },
    'moca': {
        'name': 'MOCA',
        'url': 'https://www.moca.org/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Museum of Contemporary Art, Grand Avenue and the Geffen Contemporary (downtown). Talks, tours, performances and family days, read from the Next.js server-rendered event cards; Member Only cards are dropped. Outside the Westside box, shown in the beyond tab'
    },
    'the_broad': {
        'name': 'The Broad',
        'url': 'https://www.thebroad.org/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'The Broad (downtown) programs and performance series from the Drupal event cards; each date of a series gets its own fragment URL. Outside the Westside box, shown in the beyond tab'
    },
    'caam': {
        'name': 'California African American Museum',
        'url': 'https://caamuseum.org/programs',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': 'CAAM (Exposition Park) free programs, read from the public JSON feed the programs page itself loads (/sirvy/programs); it covers a rolling three weeks. Outside the Westside box, shown in the beyond tab'
    },
    'lucas_museum': {
        'name': 'Lucas Museum',
        'url': 'https://lucasmuseum.org/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Lucas Museum of Narrative Art (Exposition Park): two weeks of the daily film program, any other public program, and the inaugural exhibitions (no closing dates stated, so filed as permanent). Members-only events are dropped. Outside the Westside box, shown in the beyond tab'
    },
    'janm': {
        'name': 'Japanese American National Museum',
        'url': 'https://www.janm.org/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'JANM (Little Tokyo) talks, workshops and performances from the Drupal event list; Members Only rows are dropped. Outside the Westside box, shown in the beyond tab'
    },
    'autry': {
        'name': 'The Autry',
        'url': 'https://theautry.org/events/calendar',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Autry Museum of the American West (Griffith Park). Reads three two-week calendar windows and keeps only rows that state their own date and time; standing programs and members-only rows are dropped. Outside the Westside box, shown in the beyond tab'
    },
    'nhm': {
        'name': 'Natural History Museum',
        'url': 'https://nhm.org/calendar',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Natural History Museum of LA County (Exposition Park). The day-grouped Drupal calendar is read for its first 16 pages (about two weeks); exhibitions and standing attractions are dropped, keeping one-offs, dated tour series and bounded runs. Outside the Westside box, shown in the beyond tab'
    },
    'la_brea_tar_pits': {
        'name': 'La Brea Tar Pits',
        'url': 'https://tarpits.org/calendar',
        'enabled': True,
        'uses_api': False,
        'note': 'La Brea Tar Pits (Miracle Mile, closed for construction) weekly Insider Tour dates from the NHMLAC Drupal calendar, parsed by the same code as the Natural History Museum. Inside the Westside box'
    },
    'grammy_museum': {
        'name': 'GRAMMY Museum',
        'url': 'https://www.grammymuseum.org/programs/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'GRAMMY Museum (L.A. Live, downtown) interviews, listening sessions and sensory-friendly days from the WordPress program list; New York rows are dropped. Outside the Westside box, shown in the beyond tab'
    },
    'la_plaza': {
        'name': 'LA Plaza de Cultura y Artes',
        'url': 'https://www.lapca.org/upcoming-programs/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'LA Plaza (El Pueblo, downtown) cooking classes, tours and talks from the WordPress program list; price and sold-out status come from the title suffix. Outside the Westside box, shown in the beyond tab'
    },
    # Web-scrapable sources (no API key needed)
    'eventbrite': {
        'name': 'Eventbrite',
        'url': 'https://www.eventbrite.com/d/ca--los-angeles/events/',
        'enabled': True,
        'uses_api': False  # We scrape the public listings
    },
    'meetup': {
        'name': 'Meetup',
        'url': 'https://www.meetup.com/find/events/?location=us--ca--los-angeles',
        'enabled': True,
        'uses_api': False  # We scrape Apollo GraphQL state from Next.js
    },
    'venice_west': {
        'name': 'The Venice West',
        'url': 'https://www.thevenicewest.com/calendar',
        'enabled': True,
        'uses_api': False  # We scrape the Webflow calendar page
    },
    'winston_house': {
        'name': 'Winston House',
        'url': 'https://www.winstonhouse.com/schedule',
        'enabled': False,  # Venue permanently closed as of 2025
        'uses_api': False,
        'note': 'Permanently closed after NYE 2024/2025. Events were announced on Instagram.'
    },
    'westside_comedy': {
        'name': "M.I.'s Westside Comedy Theater",
        'url': 'https://westsidecomedy.com/tickets/',
        'enabled': True,
        'uses_api': False,  # Uses WordPress WFEA plugin for event display
        'note': 'Comedy shows on Santa Monica 3rd Street Promenade'
    },
    'comedy_store': {
        'name': 'The Comedy Store',
        'url': 'https://thecomedystore.com/calendar',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Sunset Strip comedy club (Main, Original and Belly rooms); reads the next 14 /calendar/day/ pages of server HTML'
    },
    'hollywood_improv': {
        'name': 'Hollywood Improv',
        'url': 'https://improv.com/hollywood/calendar/',
        'enabled': True,
        'uses_api': False,
        'note': 'Melrose Ave comedy club; reads the WordPress calendar page (a.item.wtimes), year inferred from the weekday'
    },
    'laugh_factory': {
        'name': 'Laugh Factory Hollywood',
        'url': 'https://www.laughfactory.com/clubs/hollywood/shows',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Sunset Blvd comedy club; reads up to 4 pages of the Next.js server HTML (?page=N), start times from the UTC time tag'
    },
    'groundlings': {
        'name': 'The Groundlings',
        'url': 'https://www.groundlings.com/shows',
        'enabled': True,
        'uses_api': False,
        'note': 'Melrose Ave sketch/improv theatre; shows page HTML only (ticketing is behind Imperva and is never touched), weekly schedules in words expanded for up to 8 weeks'
    },
    'townhouse_venice': {
        'name': 'Townhouse & Del Monte',
        'url': 'https://www.townhousevenice.com',
        'enabled': True,
        'uses_api': False,
        'note': 'Historic Venice bar (52 Windward Ave) with live jazz, DJ nights and comedy. The calendar is ticketed through DICE, so events are read from the JSON-LD on the public DICE venue page (dice.fm/venue/townhouse-venice-d8ve)'
    },
    'soraya_jazz': {
        'name': 'Jazz at The Soraya',
        'url': 'https://thesoraya.org/en/jazz-at-naz/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Jazz at Naz and Jazz Club shows at The Soraya (CSUN, 18111 Nordhoff St, Northridge). Server-rendered series page; the year is inferred from "Thu Feb 11 | 8PM" and checked against the printed weekday. Outside the Westside box, shown in the beyond tab'
    },
    'jazz_salon': {
        'name': 'The Jazz Salon',
        'url': 'https://jazzsalon.org/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': "Sunday night jazz at Vitello's (4349 Tujunga Ave, Studio City). Hand-typed WordPress lineup (\"SUNDAY, December 6, 2026 6:30 - 9:00 PM\") parsed per dated entry; dark Sundays are skipped. Outside the Westside box, shown in the beyond tab"
    },
    'zebulon': {
        'name': 'Zebulon',
        'url': 'https://zebulon.la',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Frogtown adventurous-music club (2478 Fletcher Dr). Events are read from the JSON-LD on the public DICE venue page (dice.fm/venue/zebulon-y8bv). Outside the Westside box, shown in the beyond tab'
    },
    'the_roxy': {
        'name': 'The Roxy',
        'url': 'https://www.theroxy.com/',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': "Sunset Strip rock club (9009 W Sunset Blvd, West Hollywood). Reads the venue's public AEG events.json feed (site 81); cancelled shows skipped, prices not published. Just north of the Westside box, shown in the beyond tab"
    },
    'el_rey_theatre': {
        'name': 'El Rey Theatre',
        'url': 'https://www.theelrey.com/',
        'enabled': True,
        'uses_api': True,
        'note': "Miracle Mile concert hall (5515 Wilshire Blvd). Reads the venue's public AEG events.json feed (site 25); cancelled shows skipped, prices not published. Westside tab (inside the box west of La Brea)"
    },
    'fonda_theatre': {
        'name': 'Fonda Theatre',
        'url': 'https://www.fondatheatre.com/',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': "Hollywood concert theatre (6126 Hollywood Blvd). Reads the venue's public AEG events.json feed (site 18); cancelled shows skipped, prices not published. Beyond tab"
    },
    'the_novo': {
        'name': 'The Novo',
        'url': 'https://www.thenovodtla.com/',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': "L.A. Live concert venue (800 W Olympic Blvd, downtown). Reads the venue's public AEG events.json feed (site 17); cancelled shows skipped, prices not published. Beyond tab"
    },
    'saban_theatre': {
        'name': 'Saban Theatre',
        'url': 'https://wheremusicmeetsthesoul.com/saban-beverly-hills/',
        'enabled': True,
        'uses_api': False,
        'note': 'Beverly Hills theatre (8440 Wilshire Blvd). Reads the schema.org Event JSON-LD on the venue listing page; unpadded dates parsed leniently, show time taken from the description, price from its ticket text, rescheduled dates skipped'
    },
    'the_mint': {
        'name': 'The Mint',
        'url': 'https://themintla.com/',
        'enabled': True,
        'uses_api': False,
        'note': 'Pico/Mid-City live-music club (6010 W Pico Blvd). Homepage links each show; every listing page is read for its Event JSON-LD, set times and ticket prices'
    },
    'blue_note_la': {
        'name': 'Blue Note Los Angeles',
        'url': 'https://www.bluenotejazz.com/la/shows/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Hollywood jazz club (6372 W Sunset Blvd). Scrapes the server-rendered month grid for the current and next month; one event per show at its first set, both sets in the description. Beyond tab'
    },
    'catalina_jazz_club': {
        'name': 'Catalina Jazz Club',
        'url': 'https://catalinajazzclub.com/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Hollywood jazz club (6725 W Sunset Blvd). Reads only the home page TicketWeb list (other paths 403); year inferred from the weekday. Beyond tab'
    },
    'session_room': {
        'name': 'The Session Room',
        'url': 'https://sessionroom.co/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Gardena jazz supper club. Reads the srEvents JSON on the home page (falls back to the year-less dates list); no street address is published, so events sit at Gardena city centre. Beyond tab'
    },
    'harvelles': {
        'name': "Harvelle's",
        'url': 'https://santamonica.harvelles.com/',
        'enabled': True,
        'uses_api': False,
        'note': "Harvelle's Santa Monica blues, jazz and funk club (1432 4th St). SeatEngine JSON-LD on santamonica.harvelles.com (falls back to harvelles.com); Long Beach events are dropped"
    },
    'troubadour': {
        'name': 'Troubadour',
        'url': 'https://www.troubadour.com/events',
        'enabled': True,
        'uses_api': False,
        'note': "Troubadour (9081 Santa Monica Blvd, West Hollywood). AXS Showtime HTML list, first page only (later pages need a Referer, which is not sent); each show's page is read once for its start time"
    },
    'teragram_ballroom': {
        'name': 'Teragram Ballroom',
        'url': 'https://teragramballroom.com/',
        'enabled': True,
        'uses_api': False,
        'note': 'Teragram Ballroom (1234 W 7th St, downtown LA). TicketWeb plugin cards on the home page; year-less dates, doors time only. Beyond tab',
        'region': 'beyond'
    },
    'rockhouse_1720': {
        'name': '1720',
        'url': 'https://1720.la/',
        'enabled': True,
        'uses_api': False,
        'note': '1720 (1720 E 16th St, Arts District, downtown LA). Rockhouse Partners cards on the home page; year-less dates, door time. Beyond tab',
        'region': 'beyond'
    },
    'permanent_records_roadhouse': {
        'name': 'Permanent Records Roadhouse',
        'url': 'http://roadhouse.permanentrecordsla.com/',
        'enabled': True,
        'uses_api': False,
        'note': 'Permanent Records Roadhouse (2911 Cypress Ave, Cypress Park). Static HTML show table; year-less dates, door time, price text parsed. Beyond tab',
        'region': 'beyond'
    },
    'kulaks_woodshed': {
        'name': "Kulak's Woodshed",
        'url': 'https://kulakswoodshed.com/calendar/',
        'enabled': True,
        'uses_api': False,
        'note': "Kulak's Woodshed (5230 1/2 Laurel Canyon Blvd, North Hollywood). Hand-edited WordPress text calendar; year-less dates under month headings, open slots skipped. Beyond tab",
        'region': 'beyond'
    },
    'jazz_bakery': {
        'name': 'Jazz Bakery',
        'url': 'https://www.jazzbakery.org/shows/',
        'enabled': True,
        'uses_api': False,
        'note': "Jazz Bakery concerts at The Village Studios (1616 Butler Ave, West LA). Plain HTML /shows/ page for the date and title; each show's page adds the time and ticket price (the WP REST API is blocked by ModSecurity, so it is not used)"
    },
    'sofitel_riviera31': {
        'name': 'Sofitel Riviera 31',
        'url': 'https://www.sofitel-los-angeles.com/dining-lounge/happenings/',
        'enabled': True,
        'uses_api': False,
        'note': "Monday Jazz Night at Riviera 31, Sofitel Los Angeles (8555 Beverly Blvd). Recurring: the next 8 Mondays are generated only while the page still says 'Every Monday ... Show start at 8:30pm'; free while 'No Cover' is stated"
    },
    'georgian_room': {
        'name': 'Georgian Room',
        'url': 'https://www.thegeorgian.com/dining/the-georgian-room/',
        'enabled': True,
        'uses_api': False,
        'note': "Live-music residencies in The Georgian Room (The Georgian Hotel, 1415 Ocean Ave, Santa Monica). Series cards from the room's Happenings slider; each series' /events/<slug>/ page gives every date and its hours (capped detail fetches). Non-music hotel happenings are dropped"
    },
    'casa_del_mar': {
        'name': 'Hotel Casa del Mar',
        'url': 'https://www.hotelcasadelmar.com/dining/lobby-lounge/',
        'enabled': True,
        'uses_api': False,
        'note': "Nightly live music in the Lobby Lounge at Hotel Casa del Mar (1910 Ocean Way, Santa Monica). Reads the page's server-rendered Live Entertainment calendar (about two weeks ahead): performer, set times, bio. Other hotel happenings come via Visit Santa Monica"
    },
    'culver_hotel_jazz': {
        'name': 'Culver Hotel Jazz',
        'url': 'https://www.culverhotel.com/culver-city-california-events',
        'enabled': True,
        'uses_api': False,
        'note': "Grand Lobby jazz at The Culver Hotel (9400 Culver Blvd). Recurring: the standing hours in the page's 'Jazz Nights' block (e.g. Tue-Thu 7-10pm) are expanded over the next 2 weeks. The artist lineup is a PDF and is not read"
    },
    'vatmh': {
        'name': 'Villa Aurora & Thomas Mann House',
        'url': 'https://www.vatmh.org/en/program/current.html',
        'enabled': True,
        'uses_api': False,
        'note': 'Pacific Palisades German-exile residences: talks, screenings, open houses. HTML program list; only events at the two houses or other California venues are kept (Germany and invitation-only events dropped)'
    },
    'aviator_nation': {
        'name': 'Aviator Nation (Eventbrite)',
        'url': 'https://www.eventbrite.com/o/aviator-nation-77562713843',
        'enabled': True,
        'uses_api': False,
        'note': 'Aviator Nation Venice events via Eventbrite (retail store events).'
    },
    'aviator_dreamland': {
        'name': 'Aviator Nation Dreamland',
        'url': 'https://aviatornationdreamland.com/pages/event-calendar-custom',
        'enabled': True,
        'uses_api': False,
        'note': 'Iconic Malibu music venue featuring live performances and ticketed events. Custom Shopify calendar with tixr.com ticketing.'
    },
    'gnarwhal': {
        'name': 'Gnarwhal Coffee',
        'url': 'https://www.gnarwhalcoffee.com/events',
        'enabled': False,  # Website only shows newsletter signup form — no events calendar
        'uses_api': True,
        'note': 'Coffee shop on Main Street Santa Monica with community events'
    },
    'penmar': {
        'name': 'The Penmar',
        'url': 'https://www.eventbrite.com/o/world-of-sound-productions-34157573931',
        'enabled': True,
        'uses_api': False,  # Scrapes Eventbrite organizer page
        'note': 'Penmar Golf Course venue in Venice hosting Sunset Vibes Silent Disco and Sunset Sessions. Audited 2026-06-04: returns 0 when its current Eventbrite events are in Hermosa Beach (outside the Westside fence) — working, not broken.'
    },
    'itk_la': {
        'name': 'ITK LA',
        'url': 'https://itk.la',
        'enabled': True,
        'uses_api': False,  # Scrapes curated events calendar
        'note': 'Curated LA events calendar covering music, comedy, DJ, art, and misc events citywide'
    },
    'nerd_nite': {
        'name': 'Nerd Nite LA',
        'url': 'https://la.nerdnite.com',
        'enabled': True,
        'uses_api': False,  # Scrapes homepage for next event
        'note': 'Monthly educational entertainment event - 20-minute fun presentations across all disciplines. Audited 2026-06-04: returns 0 when the monthly event is at a non-Westside venue (e.g. Brewyard/Glendale) — working, not broken.'
    },
    'resident_advisor': {
        'name': 'Resident Advisor',
        'url': 'https://ra.co/events/us/losangeles',
        'enabled': False,  # Blocked by Cloudflare CAPTCHA protection
        'uses_api': False,
        'note': 'Leading electronic music platform. Currently blocked by Cloudflare CAPTCHA - requires CAPTCHA bypass solutions to work.'
    },
    'io_music_academy': {
        'name': 'IO Music Academy LA',
        'url': 'https://ra.co/clubs/282834',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': "Free DJ/music-production workshops at IO Music Academy's Hollywood campus, via the Resident Advisor GraphQL API. Listed on the Beyond tab (Hollywood is outside the Westside)."
    },
    'iic_la': {
        'name': 'IIC Los Angeles',
        'url': 'https://iiclosangeles.esteri.it/en/gli_eventi/calendario/',
        'enabled': True,
        'uses_api': False,
        'note': 'Italian Cultural Institute of Los Angeles - cultural events, film screenings, exhibitions, and Italian language classes'
    },
    'afdela': {
        'name': 'Alliance Française de Los Angeles',
        'url': 'https://www.afdela.org/events/',
        'enabled': True,
        'uses_api': False,
        'note': 'French cultural center offering film screenings, cultural events, workshops, and French language classes'
    },
    'raymond_kabbaz': {
        'name': 'Théâtre Raymond Kabbaz',
        'url': 'https://www.theatreraymondkabbaz.com/upcoming-events',
        'enabled': True,
        'uses_api': False,
        'note': 'Cultural theater venue on Pico Boulevard featuring music, film, dance, and theatrical performances'
    },
    'ucla_botanical': {
        'name': 'UCLA Mathias Botanical Garden',
        'url': 'https://www.botgard.ucla.edu/garden-events-news/',
        'enabled': True,
        'uses_api': False,
        'note': 'UCLA botanical garden featuring workshops, classes, tours, plant sales, and educational events'
    },
    'parks_ca': {
        'name': 'California State Parks',
        'url': 'https://events.parks.ca.gov/',
        'enabled': True,
        'uses_api': True,
        'note': 'California State Parks events in Angeles District (Malibu Creek SP, Malibu Lagoon SB, Santa Monica Mountains, etc.)'
    },
    'macaroni_kid': {
        'name': 'Macaroni Kid Santa Monica',
        'url': 'https://santamonica.macaronikid.com/events',
        'enabled': True,
        'uses_api': True,
        'note': "Kids' and family events, mostly LAPL Brentwood and West LA branch programs and Palisades Village; read from the embedded Yodel widget JSON and the widget's own page API, skipping venues scraped directly"
    },
    'santa_monica_place': {
        'name': 'Santa Monica Place',
        'url': 'https://www.santamonicaplace.com/events',
        'enabled': True,
        'uses_api': True,
        'note': 'Holiday and family entertainment on Center Plaza; Squarespace events JSON, with times read from the excerpt because the site clock is off by two hours'
    },
    'westfield_century_city': {
        'name': 'Westfield Century City',
        'url': 'https://www.westfield.com/en/united-states/centurycity/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Seasonal and family events at the mall (snow shows, Santa, classes); server-rendered cards with ISO instants, store marketing dropped'
    },
    'the_grove': {
        'name': 'The Grove',
        'url': 'https://thegrovela.com/events/',
        'enabled': True,
        'uses_api': False,
        'note': 'Seasonal and family events at The Grove (tree lighting, snowfall, Santa brunch); server-rendered WordPress cards, retail notices and member offers dropped'
    },
    'runway_playa_vista': {
        'name': 'RUNWAY Playa Vista',
        'url': 'https://www.runwayplayavista.com/events2',
        'enabled': True,
        'uses_api': True,
        'note': 'Night markets, Santa photos, carols and drives at RUNWAY Playa Vista; Squarespace events JSON'
    },
    'la_audubon': {
        'name': 'LA Audubon',
        'url': 'https://www.laaudubon.org/calendar',
        'enabled': True,
        'uses_api': True,
        'note': 'Bird walks and wetland open days (Ballona, Kenneth Hahn); Squarespace calendar JSON by month, each outing placed from its own location'
    },
    'treepeople': {
        'name': 'TreePeople',
        'url': 'https://treepeople.org/events/',
        'enabled': True,
        'uses_api': False,
        'note': 'Moonlight Hikes and concerts at the Coldwater Canyon Park amphitheatre; hand-edited WordPress page, online programs dropped'
    },
    'kinn': {
        'name': 'KINN',
        'url': 'https://luma.com/KINNevents',
        'enabled': True,
        'uses_api': False,
        'note': 'AI and technology community events hosted by KINN, listed on their Luma page'
    },
    'casual_creative': {
        'name': 'The Casual Creative',
        'url': 'https://luma.com/thecasualcreative?k=c',
        'enabled': True,
        'uses_api': False,
        'note': 'Pop-up experiences and creative workshops in Los Angeles, listed on Luma. Audited 2026-06-04: returns 0 when its Luma events are outside the Westside fence — working, not broken.'
    },
    'latechevents': {
        'name': 'LA Tech Events',
        'url': 'https://luma.com/latechevents?k=c',
        'enabled': True,
        'uses_api': False,
        'note': 'LA tech community events calendar hosted on Luma'
    },
    'beyond_baroque': {
        'name': 'Beyond Baroque',
        'url': 'https://www.eventbrite.com/o/beyond-baroque-literary-arts-center-1685240682',
        'enabled': True,
        'uses_api': False,
        'note': 'Venice-based literary arts center featuring poetry, fiction workshops, and book launches'
    },
    'apero_francophone': {
        'name': 'Apero Francophone',
        'url': 'https://www.eventbrite.com/o/apero-francophone-de-los-angeles-59137584493',
        'enabled': True,
        'uses_api': False,
        'note': 'Monthly afterwork gatherings for French expats and locals, featuring networking, food, drinks, and DJ entertainment'
    },
    'venice_beach': {
        'name': 'Venice Beach Events',
        'url': 'https://www.visitveniceca.com/calendar-2/',
        'enabled': False,  # visitveniceca.com returns empty page — no events calendar available
    },
    'weho': {
        'name': 'West Hollywood',
        'url': 'https://www.weho.org/city-government/city-departments/public-facilities/events',
        'enabled': False,  # weho.org returns 403 for all event endpoints (CloudFlare blocking)
    },
    'visit_weho': {
        'name': 'Visit West Hollywood',
        'url': 'https://www.visitwesthollywood.com/events/',
        'enabled': True,
        'uses_api': True,
        'note': "West Hollywood's tourism calendar (DoStuff-fed): clubs, comedy, theater. Public WordPress REST feed wp/v2/events, about 12 pages. Region is set per event from the venue coordinates (Westside tab inside the box, Beyond tab elsewhere in LA County); venues with their own scraper are skipped"
    },
    'aero_theater': {
        'name': 'Aero Theater',
        'url': 'https://www.americancinematheque.com/now-showing/?event_location=54',
        'enabled': True,
        'uses_api': False,
        'note': 'American Cinematheque venue in Santa Monica showing classic, independent, and international films'
    },
    'egyptian_theatre': {
        'name': 'Egyptian Theatre',
        'url': 'https://www.americancinematheque.com/now-showing/?event_location=55',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': 'American Cinematheque flagship repertory cinema on Hollywood Blvd; read from the same WordPress REST event API as the Aero (event_location=55). Outside the Westside box, shown in the beyond tab'
    },
    'los_feliz_3': {
        'name': 'Los Feliz 3',
        'url': 'https://www.americancinematheque.com/now-showing/?event_location=102',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': 'American Cinematheque repertory cinema on Vermont Ave; read from the same WordPress REST event API as the Aero (event_location=102). Outside the Westside box, shown in the beyond tab'
    },
    'vidiots': {
        'name': 'Vidiots',
        'url': 'https://vidiotsfoundation.org/coming-soon/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Eagle Rock nonprofit repertory cinema; showtimes read from the ScreeningEvent JSON-LD on the Filmbot /coming-soon/ page, one event per film per day. Outside the Westside box, shown in the beyond tab'
    },
    'brain_dead_studios': {
        'name': 'Brain Dead Studios',
        'url': 'https://studios.wearebraindead.com/coming-soon/',
        'enabled': True,
        'uses_api': False,
        'note': 'Fairfax repertory and cult cinema (inside the Westside box, so the default region); showtimes read from the ScreeningEvent JSON-LD on the Filmbot /coming-soon/ page and homepage, one event per film per day'
    },
    'new_beverly': {
        'name': 'New Beverly Cinema',
        'url': 'https://thenewbev.com/schedule/',
        'enabled': True,
        'uses_api': False,
        'note': 'Fairfax 35mm repertory house (inside the Westside box, so the default region); the monthly schedule is plain server-rendered HTML with a card per program, scraped with BeautifulSoup'
    },
    'laemmle_monica': {
        'name': 'Laemmle Monica Film Center',
        'url': 'https://www.laemmle.com/theater/monica-film-center',
        'enabled': True,
        'uses_api': False,
        'note': 'Independent and art house cinema on 2nd Street in Santa Monica'
    },
    'mudwtr': {
        'name': 'MUD\\WTR :gather',
        'url': 'https://www.mudwtrgather.com/schedule',
        'enabled': True,
        'uses_api': False,
        'note': 'Mushroom cafe and mindfulness studio offering yoga, meditation, breathwork classes and special events. Schedule via Mindbody integration.'
    },
    'culver_city': {
        'name': 'Culver City',
        'url': 'https://www.culvercity.org/Services/Events',
        'enabled': True
    },
    'bowers_museum': {
        'name': 'Bowers Museum',
        'url': 'https://www.bowers.org/index.php/programs',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Art and culture museum in Santa Ana: exhibitions, lectures, family festivals'
    },
    'getty_center': {
        'name': 'Getty Center',
        'url': 'https://www.getty.edu/calendar/',
        'enabled': True,
        'uses_api': False,
        'note': 'Major art museum in Brentwood featuring exhibitions, film screenings, lectures, and tours. Free admission.'
    },
    'getty_villa': {
        'name': 'Getty Villa',
        'url': 'https://www.getty.edu/calendar/',
        'enabled': True,
        'uses_api': False,
        'note': 'Ancient art museum in Pacific Palisades with exhibitions and educational programs. Free admission with timed tickets.'
    },
    'skirball': {
        'name': 'Skirball Cultural Center',
        'url': 'https://www.skirball.org/programs/public-programs',
        'enabled': True,
        'uses_api': False,
        'note': 'Cultural center in Brentwood featuring film, music, performances, lectures, and special events'
    },
    'museum_of_tolerance': {
        'name': 'Museum of Tolerance',
        'url': 'https://museumoftolerance.com/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Simon Wiesenthal Center museum on Pico: speaker series, screenings and talks. HubSpot HTML cards plus detail pages.'
    },
    'holocaust_museum_la': {
        'name': 'Holocaust Museum LA',
        'url': 'https://www.holocaustmuseumla.org/upcoming',
        'enabled': True,
        'uses_api': False,
        'note': 'Holocaust museum at The Grove in Fairfax: talks, screenings and performances. Wix Events list parsed from the page data.'
    },
    'craft_contemporary': {
        'name': 'Craft Contemporary',
        'url': 'https://www.craftcontemporary.org/programs/',
        'enabled': True,
        'uses_api': False,
        'note': 'Craft museum on Miracle Mile: workshops, talks, maker nights and family programs. WordPress program archive HTML, up to 3 pages.'
    },
    'venice_heritage_museum': {
        'name': 'Venice Heritage Museum',
        'url': 'https://veniceheritagemuseum.org/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Local history museum in Venice: receptions and the Venice Culture Salons. Squarespace page text with year-less dates.'
    },
    'heal_the_bay': {
        'name': 'Heal the Bay',
        'url': 'https://healthebay.org/events/',
        'enabled': True,
        'uses_api': True,
        'note': 'Santa Monica Pier Aquarium and Heal the Bay in-person events (online-only items dropped). Tribe Events REST API.'
    },
    'geffen_playhouse': {
        'name': 'Geffen Playhouse',
        'url': 'https://geffenplayhouse.org/tickets/',
        'enabled': True,
        'uses_api': False,
        'note': 'Premier theater in Westwood presenting new and classic plays'
    },
    'smplayhouse': {
        'name': 'Santa Monica Playhouse',
        'url': 'https://www.santamonicaplayhouse.com/',
        'enabled': True,
        'uses_api': True,
        'note': 'Santa Monica Playhouse shows, improv and family theatre. Tockify calendar API via the shared tockify adapter.'
    },
    'electric_lodge': {
        'name': 'Electric Lodge',
        'url': 'https://www.electriclodge.org/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Electric Lodge (Venice) performance space. Hand-built Wix events page, parsed from the page text; runs with only "select dates" are listed as one event spanning the run.'
    },
    'ucla_tft': {
        'name': 'UCLA School of Theater, Film & TV',
        'url': 'https://www.tft.ucla.edu/events/',
        'enabled': True,
        'uses_api': False,
        'note': 'UCLA TFT public productions. WordPress RSS feed for the productions, each showtime read from the production page.'
    },
    'odyssey_theatre': {
        'name': 'Odyssey Theatre',
        'url': 'https://odysseytheatre.com/whats-on/',
        'enabled': True,
        'uses_api': False,
        'note': "Odyssey Theatre Ensemble (West LA). Runs from the What's On page; performances from each run's stated weekly schedule (max 8 weeks) and dated specials."
    },
    'actors_gang': {
        'name': "The Actors' Gang",
        'url': 'https://theactorsgang.com/events',
        'enabled': True,
        'uses_api': False,
        'note': "The Actors' Gang (Culver City). Run dates and weekly schedule parsed from the events page; weekly Late Night Fridays listed 8 weeks ahead."
    },
    'kentwood_players': {
        'name': 'Kentwood Players',
        'url': 'https://kentwoodplayers.org/current.aspx',
        'enabled': True,
        'uses_api': False,
        'note': 'Kentwood Players at the Westchester Playhouse. Current show from its stated weekly schedule (dark dates honored), future shows as one event per run.'
    },
    'theatre_40': {
        'name': 'Theatre 40',
        'url': 'https://theatre40.org/productions/',
        'enabled': True,
        'uses_api': False,
        'note': "Theatre 40 (Beverly Hills High School). Dated performances from each production page's performance calendar."
    },
    'pacific_resident_theatre': {
        'name': 'Pacific Resident Theatre',
        'url': 'https://pacificresidenttheatre.org/now-playing/',
        'enabled': True,
        'uses_api': False,
        'note': 'Pacific Resident Theatre (Venice). Mainstage dated showtimes plus specials and concerts from the Now Playing page.'
    },
    'theatre_palisades': {
        'name': 'Theatre Palisades',
        'url': 'https://theatrepalisades.org/',
        'enabled': True,
        'uses_api': False,
        'note': 'Theatre Palisades shows at borrowed venues (its own stage was lost in the fire). Year-less home-page announcement parsed; known venues only.'
    },
    'broad_stage': {
        'name': 'The Broad Stage',
        'url': 'https://www.thebroadstage.org/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Performing arts venue at SMC featuring theater, dance, music, and comedy'
    },
    'the_wallis': {
        'name': 'The Wallis',
        'url': 'https://www.thewallis.org/season2627',
        'enabled': True,
        'uses_api': False,
        'note': 'Beverly Hills performing arts center; season grid plus per-performance dates from each show page JSON-LD'
    },
    'sam_first': {
        'name': 'Sam First',
        'url': 'https://www.samfirstbar.com/',
        'enabled': True,
        'uses_api': False,
        'note': 'Westchester jazz club; Wix Events data embedded in the home page, plus event pages for the overflow'
    },
    'vibrato': {
        'name': 'Vibrato Grill Jazz',
        'url': 'https://www.vibratogrilljazz.com/music',
        'enabled': True,
        'uses_api': True,
        'note': "Herb Alpert's Bel Air jazz club; Squarespace events collection read as JSON (?format=json), show time from the excerpt"
    },
    'lighthouse_cafe': {
        'name': 'The Lighthouse Cafe',
        'url': 'https://www.thelighthousecafe.net/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Hermosa Beach live-music room; daily lines of the home page calendar, only the jazz items (Sunday Jazz Brunch, Monday Jazz Jam) kept'
    },
    'highways': {
        'name': 'Highways Performance Space',
        'url': 'https://www.highwaysperformance.org/',
        'enabled': True,
        'uses_api': False,
        'note': 'Santa Monica experimental and queer performance space; Wix Events data embedded in the home page'
    },
    'pepperdine_arts': {
        'name': 'Pepperdine Center for the Arts',
        'url': 'https://arts.pepperdine.edu/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Malibu campus concerts, plays and dance; season table plus one page per show for venue and price'
    },
    'nuart_theatre': {
        'name': 'Nuart Theatre',
        'url': 'https://www.landmarktheatres.com/los-angeles/nuart-theatre',
        'enabled': True,
        'uses_api': False,
        'note': 'Classic independent cinema in West LA showing art house and cult films'
    },
    'mccabes': {
        'name': "McCabe's Guitar Shop",
        'url': 'https://www.mccabes.com/concerts-landing/',
        'enabled': True,
        'uses_api': False,
        'note': 'Legendary folk music venue in Santa Monica featuring intimate concerts'
    },
    'lodge_room': {
        'name': 'Lodge Room',
        'url': 'https://www.lodgeroomhlp.com/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Highland Park music venue (104 N Avenue 56). Tessera WordPress page: shows are read from the inline eventObjects JSON array (show and doors times, support acts); no prices published. Outside the Westside box, shown in the beyond tab'
    },
    'bellwether': {
        'name': 'The Bellwether',
        'url': 'https://thebellwetherla.com/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Concert venue in Westlake (333 S Boylston St). Server-rendered WordPress list with schema.org startDate microdata, doors time and Sold Out flag; no prices published. Outside the Westside box, shown in the beyond tab'
    },
    'the_smell': {
        'name': 'The Smell',
        'url': 'https://www.thesmell.org/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'All-ages DIY punk and indie venue in downtown LA (247 S Main St). Squarespace events collection (?format=json): the lineup, show time and price come from each item\'s excerpt. Outside the Westside box, shown in the beyond tab'
    },
    'prs_la': {
        'name': 'Philosophical Research Society',
        'url': 'https://tockify.com/eventbrite',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': 'Talks, screenings, salons and workshops in Los Feliz; Tockify JSON API, 60-day window, online-only sessions skipped'
    },
    'world_stage': {
        'name': 'The World Stage',
        'url': 'https://tockify.com/the.world.stage',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': "Leimert Park jazz venue: concerts, jam sessions and workshops; Tockify JSON API, 60-day window, children's workshops skipped"
    },
    'birds_of_a_feather': {
        'name': 'Birds of a Feather Jazz Lounge',
        'url': 'https://www.birdsofafeatherjazzlounge.com/home',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Downtown LA jazz lounge behind Au Lac; Wix Events list embedded in the home page, venue pinned (Wix pin is wrong)'
    },
    'mayflower_club': {
        'name': 'The Mayflower Club',
        'url': 'https://mayflowerclub.com/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'North Hollywood social club; schema.org Event JSON-LD on the home page (lenient dates), only big band / jazz / swing / dixieland items kept'
    },
    'cicada_club': {
        'name': 'Cicada Club',
        'url': 'https://www.cicadarestaurant.com/calendar',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Downtown LA swing and jazz supper club; Wix rich-text repeater rendered with Playwright (plain GET shows times shifted 8 h), past shows dropped'
    },
    'monday_evening_concerts': {
        'name': 'Monday Evening Concerts',
        'url': 'https://www.mondayeveningconcerts.org',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'New-music series (Colburn, Marciano, LACMA); Squarespace home page lists concerts, each detail page gives date, time and venue'
    },
    'bergamot_station': {
        'name': 'Bergamot Station Arts Center',
        'url': 'https://bergamotstation.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'note': 'Gallery complex in Santa Monica hosting art exhibitions across multiple galleries'
    },
    'sparc': {
        'name': 'SPARC',
        'url': 'https://sparcinla.org/calendar/',
        'enabled': True,
        'uses_api': True,
        'note': 'Social and Public Art Resource Center: free workshops, open houses and rituals at Bergamot Station B1 and the Venice HQ; Tribe Events REST API'
    },
    'peter_fetterman': {
        'name': 'Peter Fetterman Gallery',
        'url': 'https://www.peterfetterman.com/exhibitions/',
        'enabled': True,
        'uses_api': False,
        'note': 'Photography gallery at Bergamot Station A1; Artlogic exhibitions page (current + forthcoming), opening reception read from the show page'
    },
    'marshall_gallery': {
        'name': 'Marshall Gallery',
        'url': 'https://marshallgallery.art/exhibitions/',
        'enabled': True,
        'uses_api': False,
        'note': 'Contemporary photography gallery at Bergamot Station A6; Artlogic exhibitions page (current + forthcoming), opening reception read from the show page'
    },
    'rosegallery': {
        'name': 'ROSEGALLERY',
        'url': 'https://rosegallery.net/exhibitions/',
        'enabled': True,
        'uses_api': False,
        'note': 'Photography gallery at Bergamot Station B5b; Artlogic current/forthcoming show pages, off-site art-fair shows skipped'
    },
    'philip_martin': {
        'name': 'Philip Martin Gallery',
        'url': 'https://philipmartingallery.com/exhibitions/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Contemporary art gallery in Glassell Park; Artlogic exhibitions page (current + forthcoming), art-fair booths dropped, reception read from the show page'
    },
    'marc_selwyn': {
        'name': 'Marc Selwyn Fine Art',
        'url': 'https://www.marcselwynfineart.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'note': 'Beverly Hills gallery; Artlogic exhibitions page (current shows), reception read from the show page when published'
    },
    'roberts_projects': {
        'name': 'Roberts Projects',
        'url': 'https://www.robertsprojectsla.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'note': 'Culver City contemporary art gallery; Artlogic exhibitions page (current shows), opening reception read from the show page'
    },
    'fahey_klein': {
        'name': 'Fahey Klein Gallery',
        'url': 'https://www.faheykleingallery.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'note': 'La Brea photography gallery; Artlogic exhibitions page (current + upcoming), artist reception read from the show page'
    },
    'david_kordansky': {
        'name': 'David Kordansky Gallery',
        'url': 'https://www.davidkordanskygallery.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'note': 'Mid-City contemporary art gallery; Artlogic exhibitions page, New York shows dropped, opening reception read from the show page'
    },
    'regen_projects': {
        'name': 'Regen Projects',
        'url': 'https://www.regenprojects.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Hollywood contemporary art gallery; Artlogic current and upcoming exhibition pages, reception read from the show page'
    },
    'louis_stern': {
        'name': 'Louis Stern Fine Arts',
        'url': 'https://www.louissternfinearts.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'note': 'West Hollywood gallery; Artlogic exhibitions page (current shows), reception read from the show page'
    },
    'matthew_marks': {
        'name': 'Matthew Marks Gallery',
        'url': 'https://matthewmarks.com/exhibitions/current',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Los Angeles location only (New York shows dropped); HTML current/upcoming lists, opening date read from each show page'
    },
    'karma_gallery': {
        'name': 'Karma Gallery',
        'url': 'https://karmakarma.org/exhibitions/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Los Angeles location only (New York shows dropped); WordPress HTML exhibitions page, reception read from the show page'
    },
    'spruth_magers': {
        'name': 'Spruth Magers',
        'url': 'https://spruethmagers.com/exhibitions/',
        'enabled': True,
        'uses_api': False,
        'note': 'Spruth Magers Los Angeles (Miracle Mile) only; WordPress HTML current + upcoming pages, shows without a day-level date skipped'
    },
    'nuart_gallery': {
        'name': 'Nuart Gallery',
        'url': 'https://www.nuartgallery.com/exhibitions/',
        'enabled': True,
        'uses_api': False,
        'note': 'Contemporary art gallery at Bergamot Station B4; Artlogic exhibitions page, Santa Fe shows dropped, opening reception read from the listing blurb'
    },
    'fowler_museum': {
        'name': 'UCLA Fowler Museum',
        'url': 'https://fowler.ucla.edu/events/',
        'enabled': False,  # Disabled 2026-11-20: fowler.ucla.edu resets every automated connection (even /robots.txt, HTTP/2 and HTTP/1.1, locally and from Cloud Run); nothing scraped since 2026-10-29. Re-enable if the site starts answering
        'uses_api': False,
        'note': 'UCLA museum featuring global arts and cultures with lectures, screenings, and workshops'
    },
    'sm_farmers_market': {
        'name': 'Santa Monica Farmers Markets',
        'url': 'https://www.santamonica.gov/categories/programs/farmers-market',
        'enabled': True,
        'uses_api': False,
        'note': 'Weekly farmers markets at multiple Santa Monica locations (Wednesday, Saturday, Sunday)'
    },
    'william_turner': {
        'name': 'William Turner Gallery',
        'url': 'https://www.williamturnergallery.com/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Contemporary art gallery at Bergamot Station featuring exhibitions and art events. Audited 2026-06-04: /events is a past-exhibition archive; returns 0 when no upcoming opening/talk is listed — working, not broken.'
    },
    'la_louver': {
        'name': 'L.A. Louver',
        'url': 'https://www.lalouver.com/now.cfm',
        'enabled': True,
        'uses_api': False,
        'note': 'Venice gallery; shows from the Current & Upcoming page (loans/fair booths elsewhere dropped, stored as date ranges) plus receptions that state a date and time on the show page (capped detail fetches)'
    },
    'mak_center': {
        'name': 'MAK Center for Art and Architecture',
        'url': 'https://www.makcenter.org/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Schindler House (West Hollywood) talks and programs from the Squarespace events collection ?format=json feed; items at other sites kept only when inside the coverage area'
    },
    'venice_arts': {
        'name': 'Venice Arts',
        'url': 'https://www.venicearts.org/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Venice Arts photography/film nonprofit events from the Squarespace events collection ?format=json feed; frequently 0 upcoming, which is normal'
    },
    'laband_gallery': {
        'name': 'Laband Art Gallery',
        'url': 'https://cfa.lmu.edu/labandgallery/events/',
        'enabled': True,
        'uses_api': False,
        'note': 'LMU gallery (Westchester); current/future shows from the exhibition pages plus openings and tours from the events page. Event dates have no year: inferred as the next occurrence within 6 months, else skipped'
    },
    'richard_heller': {
        'name': 'Richard Heller Gallery',
        'url': 'https://www.richardhellergallery.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'note': 'Bergamot Station (B5a) contemporary gallery; exhibitions parsed from the Squarespace /exhibitions page (current + upcoming, stored as date ranges)'
    },
    'craig_krull': {
        'name': 'Craig Krull Gallery',
        'url': 'https://www.craigkrullgallery.com/current-exhibitions',
        'enabled': True,
        'uses_api': False,
        'note': 'Bergamot Station (B3) gallery; current/next/future Squarespace listings plus show pages (capped detail fetches) for opening receptions and artist talks that state a date and time'
    },
    'sounds_like_la': {
        'name': 'Sounds Like LA',
        'url': 'https://soundslikela.org/calendar/',
        'enabled': True,
        'uses_api': False,
        'note': 'Free public music series in LA parks featuring local artists'
    },
    'the_crow': {
        'name': 'The Crow',
        'url': 'https://www.crowcomedy.com/shows',
        'enabled': True,
        'uses_api': False,
        'note': 'Comedy shows at The Crow (Bergamot Station F4). Squarespace page with an eventscalendar.co widget drawn client-side in a shadow root; rendered with Playwright and parsed from the venue\'s own page (widget API not called directly). Lists the next ~30 shows; multi-week class series are listed at their first session.'
    },
    'old_town_music_hall': {
        'name': 'Old Town Music Hall',
        'url': 'https://prod5.agileticketing.net/websales/pages/list.aspx?epguid=046f24e9-20f3-4095-9ab6-2596f53377e0&',
        'enabled': False,  # Shelved. Two reasons were recorded; only the second still holds:
        # (1) Agile Ticketing sat behind Imperva/Incapsula bot protection (edet=12 JS challenge).
        #     As of 2026-08-10 this no longer blocks -- a direct run returns 59 upcoming events.
        # (2) The venue is in El Segundo, outside the Westside geo-fence. This is the reason it
        #     stays off, so re-enabling is a coverage decision, not a scraper fix.
        'uses_api': False,
        'note': 'Historic cinema and music venue in El Segundo showing classic films and live performances with Wurlitzer organ'
    },
    'papille_gustative': {
        'name': 'Papille Gustative',
        'url': 'https://papillegustativela.com/santa-monica-main-street-santa-monica-papille-gustative-events',
        'enabled': False,  # Domain does not resolve — website appears to be offline
        'uses_api': False,
        'note': 'Farm-to-table cafe-restaurant on Santa Monica Blvd featuring seasonal events and holiday celebrations'
    },
    'recreation_cafe': {
        'name': 'Recreation Cafe',
        'url': 'https://www.recreation.cafe/events-1',
        'enabled': True,
        'uses_api': False,
        'note': 'Social club and cafe in LA offering community events, workshops, and creative meetups'
    },
    'jamesons_pub': {
        'name': "Jameson's Pub - Santa Monica",
        'url': 'https://santamonica.jamesonsirishpub.com/santa-monica-jameson-s-pub-santa-monica-events',
        'enabled': True,
        'uses_api': False,
        'note': 'Authentic Irish pub in Santa Monica featuring sports viewing, holiday celebrations, live music, and pub events'
    },
    'shore_hotel': {
        'name': 'Shore Hotel',
        'url': 'https://www.shorehotel.com/events',
        'enabled': True,
        'uses_api': True,
        'note': 'Oceanfront hotel in Santa Monica curating a local events calendar of concerts, farmers markets, festivals, and more'
    },
    'downtown_sm': {
        'name': 'Downtown Santa Monica',
        'url': 'https://downtownsm.com/events-calendar',
        'enabled': True,
        'uses_api': False,
        'note': 'Official Downtown Santa Monica events calendar covering live music, markets, arts, and community events'
    },
    'smdp': {
        'name': 'Santa Monica Daily Press',
        'url': 'https://www.smdp.com/events/',
        'enabled': False,  # Shelved 2026-05-29: the /events/feed/ RSS is abandoned — newest item
        # is ~175 days old, the rest 1.5-2 years. Scraper correctly refuses to backdate them, so it
        # always yields 0. Re-enable only if SMDP publishes a fresh events feed/listing.
        'uses_api': False,
        'note': 'Santa Monica Daily Press events coverage via RSS feed'
    },
    'bungalow_sm': {
        'name': 'The Bungalow Santa Monica',
        'url': 'https://thebungalow.com/santa-monica/happenings/',
        'enabled': True,
        'uses_api': False,
        'note': 'Popular Santa Monica bar and event venue featuring weekly trivia, DJ nights, themed parties, and community events'
    },
    'fairmont_miramar': {
        'name': 'Fairmont Miramar Hotel',
        'url': 'https://www.fairmont-miramar.com/explore/events-calendar/',
        'enabled': True,
        'uses_api': True,
        'note': 'Landmark oceanfront hotel in Santa Monica offering live music, jazz nights, afternoon tea, holiday events, and seasonal experiences'
    },
    'unlikely_collaborators': {
        'name': 'Unlikely Collaborators',
        'url': 'https://www.salons.unlikelycollaborators.com/',
        'enabled': True,
        'uses_api': False,
        'note': 'Free Spark Salons (consciousness/neuroscience/psychology/arts talks) held in person in Santa Monica (1520 2nd St) and streamed online; venue hardcoded since the site reveals it only on Eventbrite'
    },
    'losangelesfunevents': {
        'name': 'Los Angeles Fun Events',
        'url': 'https://www.losangelesfunevents.com/',
        'enabled': True,
        'uses_api': False,
        'note': 'Off the Couch Adventures LLC recurring events (musicians nights, karaoke, comedy, singles socials, watch parties) at Weary Livers, 2819 Pico Blvd, Santa Monica; events parsed from the Wix data blob embedded in the listing page'
    },
    'corner_door': {
        'name': 'The Corner Door',
        'url': 'https://www.the-corner-door.com/upcoming-events',
        'enabled': True,
        'uses_api': False,
        'note': 'Culver City bar (12477 Washington Blvd) with DJ/vinyl nights, comedy, and trivia; events are hand-authored Squarespace content blocks with weekday+month.day dates (year inferred from the weekday)'
    },
    'boulevard_music': {
        'name': 'Boulevard Music',
        'url': 'https://www.boulevardmusic.com/events/',
        'enabled': True,
        'uses_api': True,
        'note': 'Culver City guitar shop and listening room (4316 Sepulveda Blvd); concerts read from The Events Calendar REST API (/wp-json/tribe/events/v1/events). The API carries no venue record, so venue name/address/coordinates are constants in the scraper'
    },
    'grateful_giraffes': {
        'name': 'Grateful Giraffes',
        'url': 'https://app.grateful.gg/events',
        'enabled': True,
        'uses_api': True,
        'note': "LA gratitude/wellness community (salons, sound baths, bootcamps, dinners), mostly Westside. Switched 2026-11-19 to the publisher's documented public feed https://app.grateful.gg/events.json (upcoming events only, no key): the old entity API now returns HTTP 410 'not available on staging'. The feed gives only a city per event (street addresses go to confirmed guests), so the scraper passes that city to the shared geo-filter, which keeps Westside cities (Culver City, Topanga) and drops the rest (Austin, bare 'Los Angeles'); online events are skipped"
    },
    'culver_steps': {
        'name': 'The Culver Steps',
        'url': 'https://theculversteps.com/happenings/',
        'enabled': False,  # Disabled 2026-09-11: the source stopped publishing
        # events. /happenings/ was a WPBakery grid of plaza programming (sunset
        # yoga, kids' play mornings, summer concerts); it is now an ordinary
        # WordPress post archive whose three newest entries are press releases
        # from 2022-2023, and the /directory/ detail pages the cards linked to
        # are gone. Nothing on the site lists events any more, so this is a dead
        # source rather than a broken selector. Re-enable if plaza programming
        # returns; the parser itself still works against the old markup.
        'uses_api': False,
        'note': "Free public programming at the Culver Steps plaza (9300 Culver Blvd): sunset yoga, kids' play mornings, summer concerts. Hand-authored WPBakery cards with undated free-text schedules; years are inferred from the stated weekday and weekly series are expanded per occurrence. Open-ended series with no end date are skipped rather than projected forward"
    },

    # These four shipped with working scrapers, tests and logos but no entry
    # here, so `registry.get_enabled_scraper_names()` -- which reads this dict --
    # silently never ran them. A scraper missing from EVENT_SOURCES is dead code
    # that looks alive: it fails no test and logs no error. All four are Santa
    # Monica venues whose events pass the geo filter.
    'venice_book_club': {
        'name': 'Venice Book Club',
        'url': 'https://luma.com/venicebookclub',
        'enabled': True,
        'uses_api': True,
        'note': 'Luma calendar; book club meetups around Venice/Mar Vista (often at Saba Coffee Shop)'
    },
    'zinque': {
        'name': 'Zinqué',
        'url': 'https://lezinque.com/community',
        'enabled': True,
        'uses_api': False,
        'note': 'French restaurant group; live music, DJ nights and aperitivo at the Venice and Malibu locations'
    },
    'crashspace': {
        'name': 'CRASH Space',
        'url': 'https://blog.crashspace.org/events/',
        'enabled': True,
        'uses_api': True,
        'note': 'Culver City hackerspace; reads the public Google Calendar ICS feed'
    },
    'anima_mundi': {
        'name': 'Anima Mundi Herbals',
        'url': 'https://animamundiherbals.com/pages/event-calendar',
        'enabled': True,
        'uses_api': True,
        'note': 'Venice apothecary (417 Rose Ave); ticketed ceremonies and workshops sold as Shopify products'
    },
    'practical_philosophy': {
        'name': 'Practical Philosophy Club',
        'url': 'https://www.meetup.com/practical-philosophy-club-los-angeles/events/',
        'enabled': True,
        'uses_api': False,
        'note': "Weekly philosophy discussion at Father's Office, Helms Bakery District, Culver City"
    },
    'carlson_park': {
        'name': 'Dr Paul Carlson Park',
        'url': 'https://momentsapp.no/events/los-angeles/venue/dr-paul-carlson-park',
        'enabled': False,  # Disabled 2026-11-19: every request (local and Cloud Run) gets a 429 "Vercel Security Checkpoint" bot challenge; nothing scraped since 2026-10-18
        'uses_api': False,
        'note': 'Culver City park; free recurring community classes listed via Moments JSON-LD'
    },
    'one_hotel_weho': {
        'name': '1 Hotel West Hollywood',
        'url': 'https://www.1hotels.com/west-hollywood/do/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Sunset Blvd hotel; wellness, rooftop and pool programming (JS-rendered Drupal view)'
    },
    'hotel_june': {
        'name': 'Hotel June',
        'url': 'https://www.thehoteljune.com/west-los-angeles/happenings/',
        'enabled': True,
        'uses_api': False,
        'note': 'West LA hotel (8639 Lincoln Blvd); weekly programming at Caravan Cantina, read from JSON-LD'
    },
    'europeans_mingle': {
        'name': 'Europeans Mingle',
        'url': 'https://www.meetup.com/europeans-mingle-meetup-group/',
        'enabled': True,
        'uses_api': False,
        'note': 'Social mixers and beach meetups around Santa Monica'
    },
    'hollywood_roosevelt': {
        'name': 'The Hollywood Roosevelt',
        'url': 'https://www.thehollywoodroosevelt.com/happenings/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Hollywood hotel; cabaret, magic, pool parties. Outside the Westside box, shown in the beyond tab'
    },
    'arts_2220': {
        'name': '2220 Arts + Archives',
        'url': 'https://www.2220arts.org/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Historic Filipinotown arts space (2220 Beverly Blvd); concerts, screenings, readings. The site only embeds a DICE widget, so events are read from the JSON-LD on the public DICE venue page (dice.fm/venue/2220-arts--archives-bdyv). Outside the Westside box, shown in the beyond tab'
    },
    'ica_la': {
        'name': 'ICA LA',
        'url': 'https://www.theicala.org/en/calendar',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'DTLA Arts District contemporary art museum (1717 E 7th St); talks, tours, screenings, performances with start times. Read from the server-rendered calendar HTML (year inferred; offsite events dropped). Outside the Westside box, shown in the beyond tab'
    },
    'armory_arts': {
        'name': 'Armory Center for the Arts',
        'url': 'https://armoryarts.org/calendar/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Pasadena arts center (145 N Raymond Ave); workshops, talks, sales, free community events. Upcoming cards from the HTML listing, times and price from the JSON-LD Event on each event page. Outside the Westside box, shown in the beyond tab'
    },
    'charlie_james': {
        'name': 'Charlie James Gallery',
        'url': 'https://www.cjamesgallery.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Chinatown gallery (969 Chung King Rd); current exhibition and its stated opening reception. Squarespace blog JSON; the run and reception dates are read from the post text. Outside the Westside box, shown in the beyond tab'
    },
    'one_archives': {
        'name': 'ONE Archives at USC',
        'url': 'https://one.usc.edu/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'West Adams LGBTQ archive and museum (909 W Adams Blvd, USC Libraries); exhibitions kept while on view plus timed programs. Drupal HTML event cards. Outside the Westside box, shown in the beyond tab'
    },
    'lace': {
        'name': 'LACE',
        'url': 'https://welcometolace.org/events/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Hollywood contemporary art space (6522 Hollywood Blvd); mostly off-site events and benefits. WordPress posts whose date, time, venue and address are read from the excerpt text. Outside the Westside box, shown in the beyond tab'
    },
    'corey_helford': {
        'name': 'Corey Helford Gallery',
        'url': 'https://coreyhelfordgallery.com/shows/corey-helford/year:2026/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Boyle Heights lowbrow and pop-surrealist gallery (571 S Anderson St); solo shows kept while on view. Hand-built HTML show grid by year, dates only. Outside the Westside box, shown in the beyond tab'
    },
    'giant_robot': {
        'name': 'Giant Robot',
        'url': 'https://www.giantrobot.com/blogs/gr-news.atom',
        'enabled': True,
        'uses_api': False,
        'note': 'West LA pop-art and illustration galleries (2062 and 2017 Sawtelle Blvd). Shopify Atom feed; runs, receptions and one-day events read from the post title and text'
    },
    'tag_gallery': {
        'name': 'TAG Gallery',
        'url': 'https://www.taggallery.net/tag-events',
        'enabled': True,
        'uses_api': False,
        'note': 'Artist-run gallery on Miracle Mile (5458 Wilshire Blvd). Squarespace events JSON for receptions and talks, plus coming shows from the home page cards'
    },
    'shoshana_wayne': {
        'name': 'Shoshana Wayne Gallery',
        'url': 'https://www.shoshanawayne.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'note': 'West Adams contemporary gallery (5247 W Adams Blvd). Current shows and receptions read from the exhibitions page text'
    },
    'dataland': {
        'name': 'DATALAND',
        'url': 'https://dataland.art/exhibitions',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Refik Anadol\'s museum of AI arts at The Grand LA (100 S Grand Ave). Exhibition dates from the Next.js page payload. Outside the Westside box, shown in the beyond tab'
    },
    'marciano': {
        'name': 'Marciano Art Foundation',
        'url': 'https://marcianoartfoundation.org/events/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Free contemporary art foundation (4357 Wilshire Blvd): exhibitions, listening sessions, films. Schema.org microdata in the HTML. Outside the Westside box, shown in the beyond tab'
    },
    'the_brick': {
        'name': 'The Brick',
        'url': 'https://the-brick.org/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Nonprofit art space, formerly LAXART (518 N Western Ave): shows, talks, concerts. Squarespace grids for dates, detail pages for times. Outside the Westside box, shown in the beyond tab'
    },
    'human_resources': {
        'name': 'Human Resources LA',
        'url': 'https://www.h-r.la/events/',
        'enabled': True,
        'uses_api': True,
        'region': 'beyond',
        'note': 'Chinatown performance and sound art space (410 Cottage Home St). Tribe REST API; performance times read from the text. Outside the Westside box, shown in the beyond tab'
    },
    'coaxial_arts': {
        'name': 'Coaxial Arts',
        'url': 'https://pools.events/o/coaxial_arts/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Experimental sound, video and performance space (1815 S Main St). pools.events organiser page, JSON-LD on each event. Outside the Westside box, shown in the beyond tab'
    },
    'fulcrum_arts': {
        'name': 'Fulcrum Arts',
        'url': 'https://www.fulcrumarts.org/exhibitions-programs/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Pasadena art-and-science and sound art space (544 N Fair Oaks Ave). WordPress program cards. Outside the Westside box, shown in the beyond tab'
    },
    'musichead': {
        'name': 'Musichead Gallery',
        'url': 'https://musichead.com/pages/gallery-events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Hollywood music photography gallery (7420 Sunset Blvd): shows, talks, listening parties. Shopify page banners. Outside the Westside box, shown in the beyond tab'
    },
    'vielmetter': {
        'name': 'Vielmetter Los Angeles',
        'url': 'https://vielmetter.com/exhibitions/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Downtown gallery (1700 S Santa Fe Ave). Schema.org date microdata. Outside the Westside box, shown in the beyond tab'
    },
    'night_gallery': {
        'name': 'Night Gallery',
        'url': 'https://www.nightgallery.ca/exhibitions',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Downtown gallery (2050 Imperial St). Exhibit-E grid; years come from each show page. Outside the Westside box, shown in the beyond tab'
    },
    'francois_ghebaly': {
        'name': 'Francois Ghebaly',
        'url': 'https://ghebaly.com/exhibitions/current/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Downtown gallery (2245 E Washington Blvd). Artlogic; New York shows are dropped. Outside the Westside box, shown in the beyond tab'
    },
    'nicodim': {
        'name': 'Nicodim Gallery',
        'url': 'https://www.nicodimgallery.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Downtown gallery (1700 S Santa Fe Ave). Exhibit-E; New York and Bucharest shows are dropped. Outside the Westside box, shown in the beyond tab'
    },
    'luis_de_jesus': {
        'name': 'Luis De Jesus Los Angeles',
        'url': 'https://www.luisdejesus.com/exhibitions',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Downtown gallery (1110 Mateo St). Exhibit-E. Outside the Westside box, shown in the beyond tab'
    },
    'wilding_cran': {
        'name': 'Wilding Cran Gallery',
        'url': 'https://wildingcran.com/exhibitions/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'East Hollywood gallery (607 N Western Ave), formerly downtown. Artlogic. Outside the Westside box, shown in the beyond tab'
    },
    'clockshop': {
        'name': 'Clockshop',
        'url': 'https://clockshop.org/events/',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Frogtown arts group (2806 Clearwater St): art, talks and nature walks, often at LA State Historic Park. WordPress cards. Outside the Westside box, shown in the beyond tab'
    },
    'gallery_platform': {
        'name': 'Gallery Platform LA',
        'url': 'https://www.galleryplatform.la/events',
        'enabled': True,
        'uses_api': False,
        'region': 'beyond',
        'note': 'Gallery Association calendar: openings and talks across LA. Openings at galleries with their own scraper are skipped. Beyond tab, except galleries inside the Westside box'
    },
    'social_lingo_la': {
        'name': 'Social Lingo LA',
        'url': 'https://www.meetup.com/social-lingo-la/',
        'enabled': True,
        'uses_api': False,
        'note': 'Language-exchange socials around the Westside'
    },
    'silicon_beach_locals': {
        'name': 'Silicon Beach Locals',
        'url': 'https://www.meetup.com/silicon-beach-locals-meetup-group/',
        'enabled': True,
        'uses_api': False,
        'note': 'Tech and founder meetups in the Silicon Beach corridor'
    },
    'la_social_meetup': {
        'name': 'LA Social Meetup',
        'url': 'https://www.meetup.com/meetup-group-rxiwtjjq/',
        'enabled': True,
        'uses_api': False,
        'note': 'Meetup group with an auto-generated slug; social events around LA'
    },
    'bodega_wine_bar': {
        'name': 'Bodega Wine Bar',
        'url': 'https://bodegawinebar.com/specials',
        'enabled': True,
        'uses_api': False,
        'note': 'Santa Monica wine bar; weekly specials transcribed from poster images, gated on those posters still being published'
    },
    'vino_y_vinyl': {
        'name': 'Vino Y Vinyl',
        'url': 'https://www.universe.com/users/6966c1ee369af8002bc61683',
        'enabled': True,
        'uses_api': False,
        'note': 'Wine + live music + vinyl pop-ups, usually at Saba Surf & Cafe; ticketed via Universe'
    },
    'brightside': {
        'name': 'Brightside California Kitchen',
        'url': 'https://brightsidecaliforniakitchen.com/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Santa Monica restaurant (2901 Ocean Park Blvd) hosting live music, trivia and community nights'
    },
    'la_puglia': {
        'name': 'La Puglia',
        'url': 'https://lapuglia.us/events',
        'enabled': True,
        'uses_api': False,
        'note': 'Italian restaurant in Santa Monica (2830 Ocean Park Blvd) with live music and supper-club evenings'
    },
    'tripp': {
        'name': 'Tripp',
        'url': 'https://www.tripsantamonica.com/trip-santa-monica-events',
        'enabled': True,
        'uses_api': False,
        # Reads the "Weekly Shows" page, NOT /calendar. The calendar is an
        # eventscalendar.co widget in an iframe that only loads data with a
        # Wix-signed `instance` token, so /calendar contains no events at all --
        # pointing here is what took this scraper from 0 events to working.
        'note': 'TRiP Santa Monica (2101 Lincoln Blvd), a bar/music room with standing weekly nights (Friday trivia, Monday open mic). Weekly shows are expanded into occurrences over an 8-week horizon since the source gives no end date'
    },
    'victorian': {
        'name': 'The Victorian',
        'url': 'https://www.thevictorian.com/what-s-on',
        'enabled': True,
        'uses_api': False,
        'note': 'Historic Main Street venue in Santa Monica (2640 Main St) hosting music, markets and private events'
    }
}

# Geocoding Cache Settings
GEOCODE_CACHE_FILE = 'data/geocode_cache.json'

# Search Settings
DEFAULT_SEARCH_LIMIT = 100
MAX_SEARCH_RESULTS = 500

# Map Settings
MAP_ZOOM_DEFAULT = 11
MAP_MARKER_CLUSTER_THRESHOLD = 50
# The map plots every matching event as a clustered pin, so it is not bound by
# the list view's page size (DEFAULT_SEARCH_LIMIT). Leaflet.markercluster
# handles thousands of markers; this cap just bounds the JSON payload.
MAP_MAX_EVENTS = int(os.getenv('MAP_MAX_EVENTS', '5000'))


# ---------------------------------------------------------------------------
# Startup configuration validation
# ---------------------------------------------------------------------------
def validate_config():
    """Emit warnings for risky or incomplete configuration at startup.

    Non-fatal by design: the app still boots, but operators get a clear signal
    when a security-relevant setting is misconfigured. Called from the web app
    lifespan startup.
    """
    import logging
    logger = logging.getLogger(__name__)
    is_production = os.getenv('ENVIRONMENT') == 'production'

    # Admin auth enabled but credentials missing -> every admin request 401s.
    if ENABLE_ADMIN_AUTH and (not ADMIN_USERNAME or not ADMIN_PASSWORD):
        logger.warning(
            'ENABLE_ADMIN_AUTH is true but ADMIN_USERNAME/ADMIN_PASSWORD are '
            'unset; the admin analytics dashboard will reject ALL requests. '
            'Set both env vars or disable ENABLE_ADMIN_AUTH.'
        )

    # Admin auth disabled in production -> analytics dashboard is public.
    if is_production and not ENABLE_ADMIN_AUTH:
        logger.warning(
            'Running in production with ENABLE_ADMIN_AUTH disabled; '
            '/admin/analytics is publicly accessible. Set ENABLE_ADMIN_AUTH=true '
            'plus ADMIN_USERNAME/ADMIN_PASSWORD to protect it.'
        )

    # Default session secret in production -> session cookies are forgeable.
    if is_production and SESSION_SECRET_KEY == 'dev-secret-key-change-in-production':
        logger.warning(
            'SESSION_SECRET_KEY is using the insecure development default in '
            'production; set a strong random SESSION_SECRET_KEY env var.'
        )

    return True
