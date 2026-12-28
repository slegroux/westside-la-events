"""
Central scraper registry used by scraper runners.
"""
from typing import Dict, List, Type

import config

from .academy_museum import AcademyMuseumScraper
from .aeg_venues import ElReyTheatreScraper, FondaTheatreScraper, TheNovoScraper, TheRoxyScraper
from .aero_theater import AeroTheaterScraper, EgyptianTheatreScraper, LosFeliz3Scraper
from .afdela import AFdelaScraper
from .apero_francophone import AperoFrancophoneScraper
from .arcana_books import ArcanaBooksScraper
from .armory_arts import ArmoryArtsScraper
from .arts_2220 import Arts2220Scraper
from .artlogic import (
    DavidKordanskyGalleryScraper,
    FaheyKleinGalleryScraper,
    LouisSternFineArtsScraper,
    MarcSelwynFineArtScraper,
    MarshallGalleryScraper,
    NuartGalleryScraper,
    PeterFettermanGalleryScraper,
    PhilipMartinGalleryScraper,
    RegenProjectsScraper,
    RobertsProjectsScraper,
    RoseGalleryScraper,
)
from .autry import AutryScraper
from .aviator_dreamland import AviatorDreamlandScraper
from .aviator_nation import AviatorNationScraper
from .bellwether import BellwetherScraper
from .bergamot_squarespace import CraigKrullGalleryScraper, RichardHellerGalleryScraper
from .bergamot_station import BergamotStationScraper
from .beyond_baroque import BeyondBaroqueScraper
from .birds_of_a_feather import BirdsOfAFeatherScraper
from .blue_note_la import BlueNoteLAScraper
from .boulevard_music import BoulevardMusicScraper
from .broad_stage import BroadStageScraper
from .brightside import BrightsideScraper
from .caam import CAAMScraper
from .cap_ucla import CAPUCLAScraper
from .casa_del_mar import CasaDelMarScraper
from .charlie_james import CharlieJamesGalleryScraper
from .corey_helford import CoreyHelfordGalleryScraper
from .craft_contemporary import CraftContemporaryScraper
from .casual_creative import CasualCreativeScraper
from .catalina_jazz_club import CatalinaJazzClubScraper
from .cicada_club import CicadaClubScraper
from .civicplus_ical import BeverlyHillsScraper, InglewoodScraper, MalibuScraper
from .comedy_store import ComedyStoreScraper
from .corner_door import CornerDoorScraper
from .columbia_space_center import ColumbiaSpaceCenterScraper
from .culver_city import CulverCityScraper
from .culver_hotel_jazz import CulverHotelJazzScraper
from .culver_steps import CulverStepsScraper
from .discover_la import DiscoverLAScraper
from .electric_lodge import ElectricLodgeScraper
from .eventbrite import EventbriteScraper
from .filmbot import BrainDeadStudiosScraper, VidiotsScraper
from .fowler_museum import FowlerMuseumScraper
from .geffen_playhouse import GeffenPlayhouseScraper
from .georgian_room import GeorgianRoomScraper
from .grateful_giraffes import GratefulGiraffesScraper
from .griffith_observatory import GriffithObservatoryScraper
from .groundlings import GroundlingsScraper
from .bowers import BowersScraper
from .getty import GettyCenterScraper, GettyVillaScraper
from .gnarwhal import GnarwhalScraper
from .grammy_museum import GrammyMuseumScraper
from .hammer import HammerScraper
from .heal_the_bay import HealTheBayScraper
from .harvelles import HarvellesScraper
from .hollywood_improv import HollywoodImprovScraper
from .holocaust_museum_la import HolocaustMuseumLAScraper
from .ica_la import ICALAScraper
from .iic_la import IICLAScraper
from .itk_la import ITKLAScraper
from .jamesons_pub import JamesonsPubScraper
from .janm import JANMScraper
from .jazz_bakery import JazzBakeryScraper
from .jazz_salon import JazzSalonScraper
from .kcrw import KCRWScraper
from .kidspace import KidspaceScraper
from .kinn import KinnScraper
from .kulaks_woodshed import KulaksWoodshedScraper
from .la_audubon import LAAudubonScraper
from .la_galleries import KarmaGalleryScraper, MatthewMarksGalleryScraper, SpruethMagersGalleryScraper
from .laband_gallery import LabandGalleryScraper
from .laugh_factory import LaughFactoryScraper
from .lace import LACEScraper
from .lbma import LBMAScraper
from .lacma import LACMAScraper
from .lacounty_library import LACountyLibraryScraper
from .laemmle_monica import LaemmleMonicaScraper
from .laist import LAistScraper
from .la_louver import LALouverScraper
from .la_plaza import LAPlazaScraper
from .la_puglia import LaPugliaScraper
from .losangelesfunevents import LosAngelesFunEventsScraper
from .latechevents import LATechEventsScraper
from .lighthouse_cafe import LighthouseCafeScraper
from .lodge_room import LodgeRoomScraper
from .lucas_museum import LucasMuseumScraper
from .macaroni_kid import MacaroniKidSantaMonicaScraper
from .mak_center import MakCenterScraper
from .mayflower_club import MayflowerClubScraper
from .mccabes import McCabesScraper
from .media_art import (
    CoaxialArtsScraper,
    DatalandScraper,
    FulcrumArtsScraper,
    HumanResourcesScraper,
    MarcianoArtFoundationScraper,
    MusicheadGalleryScraper,
    TheBrickScraper,
)
from .meetup import MeetupScraper
from .moca import MOCAScraper
from .monday_evening_concerts import MondayEveningConcertsScraper
from .molaa import MOLAAScraper
from .mudwtr import MudWtrScraper
from .museum_of_tolerance import MuseumOfToleranceScraper
from .nerd_nite import NerdNiteScraper
from .new_beverly import NewBeverlyScraper
from .nhmlac import LaBreaTarPitsScraper, NaturalHistoryMuseumScraper
from .nuart_theatre import NuartTheatreScraper
from .old_town_music_hall import OldTownMusicHallScraper
from .one_archives import OneArchivesScraper
from .papille_gustative import PapilleGustativeScraper
from .parks_ca import ParksCaliforniaScraper
from .penmar import PenmarScraper
from .pepperdine_arts import PepperdineArtsScraper
from .permanent_records_roadhouse import PermanentRecordsRoadhouseScraper
from .raymond_kabbaz import RaymondKabbazScraper
from .redcat import RedcatScraper
from .recreation_cafe import RecreationCafeScraper
from .resident_advisor import ResidentAdvisorScraper
from .rockhouse_1720 import Rockhouse1720Scraper
from .runway_playa_vista import RunwayPlayaVistaScraper
from .io_music_academy import IOMusicAcademyScraper
from .saban_theatre import SabanTheatreScraper
from .santa_monica import SantaMonicaScraper
from .santa_monica_place import SantaMonicaPlaceScraper
from .santamonica_events import SantaMonicaEventsScraper
from .session_room import SessionRoomScraper
from .skirball import SkirballScraper
from .small_theaters import (
    ActorsGangScraper, KentwoodPlayersScraper, OdysseyTheatreScraper,
    PacificResidentTheatreScraper, Theatre40Scraper, TheatrePalisadesScraper,
)
from .smplayhouse import SantaMonicaPlayhouseScraper
from .soraya_jazz import SorayaJazzScraper
from .sparc import SparcScraper
from .sm_farmers_market import SantaMonicaFarmersMarketScraper
from .sofitel_riviera31 import SofitelRiviera31Scraper
from .sounds_like_la import SoundsLikeLAScraper
from .teragram_ballroom import TeragramBallroomScraper
from .the_broad import TheBroadScraper
from .the_crow import TheCrowScraper
from .the_grove import TheGroveScraper
from .the_mint import TheMintScraper
from .the_smell import TheSmellScraper
from .the_wallis import TheWallisScraper
from .timeout import TimeoutScraper
from .tockify import PhilosophicalResearchSocietyScraper, WorldStageScraper
from .townhouse_venice import TownhouseVeniceScraper
from .treepeople import TreePeopleScraper
from .tripp import TrippScraper
from .troubadour import TroubadourScraper
from .ucla import UCLAScraper
from .ucla_botanical import UCLABotanicalScraper
from .ucla_design import UCLADesignScraper
from .ucla_film_archive import UCLAFilmArchiveScraper
from .ucla_music import UCLAMusicScraper
from .ucla_tft import UCLATheaterFilmTVScraper
from .venice_arts import VeniceArtsScraper
from .venice_beach import VeniceBeachScraper
from .venice_heritage_museum import VeniceHeritageMuseumScraper
from .village_well import VillageWellScraper
from .visit_weho import VisitWestHollywoodScraper
from .vatmh import VATMHScraper
from .venice_west import VeniceWestScraper
from .vibrato import VibratoScraper
from .victorian import VictorianScraper
from .west_hollywood import WestHollywoodScraper
from .wende_museum import WendeMuseumScraper
from .westfield_century_city import WestfieldCenturyCityScraper
from .westside_comedy import WestsideComedyScraper
from .downtown_galleries import (
    ClockshopScraper, GalleryPlatformScraper, GhebalyScraper, LuisDeJesusScraper,
    NicodimScraper, NightGalleryScraper, VielmetterScraper, WildingCranScraper,
)
from .westside_galleries import GiantRobotScraper, ShoshanaWayneScraper, TAGGalleryScraper
from .william_turner import WilliamTurnerScraper
from .wix_events import HighwaysScraper, SamFirstScraper
from .downtown_sm import DowntownSMScraper
from .fairmont_miramar import FairmontMiramarScraper
from .shore_hotel import ShoreHotelScraper
from .smdp import SMDPScraper
from .winston_house import WinstonHouseScraper
from .bungalow_sm import BungalowSMScraper
from .unlikely_collaborators import UnlikelyCollaboratorsScraper
from .venice_book_club import VeniceBookClubScraper
from .zebulon import ZebulonScraper
from .zinque import ZinqueScraper
from .crashspace import CrashSpaceScraper
from .anima_mundi import AnimaMundiScraper
from .meetup_groups import (
    PracticalPhilosophyClubScraper,
    EuropeansMingleScraper,
    SocialLingoLAScraper,
    SiliconBeachLocalsScraper,
    MeetupGroupRxiwtjjqScraper,
)
from .momentsapp import CarlsonParkScraper
from .one_hotel_weho import OneHotelWeHoScraper
from .hotel_june import HotelJuneScraper
from .hollywood_roosevelt import HollywoodRooseveltScraper
from .bodega_wine_bar import BodegaWineBarScraper
from .vino_y_vinyl import VinoYVinylScraper


SCRAPER_MAP: Dict[str, Type] = {
    'santa_monica': SantaMonicaScraper,
    'santamonica_events': SantaMonicaEventsScraper,
    'timeout': TimeoutScraper,
    'kcrw': KCRWScraper,
    'laist': LAistScraper,
    'discover_la': DiscoverLAScraper,
    'eventbrite': EventbriteScraper,
    'ucla': UCLAScraper,
    'ucla_design': UCLADesignScraper,
    'hammer': HammerScraper,
    'wende_museum': WendeMuseumScraper,
    'molaa': MOLAAScraper,
    'lbma': LBMAScraper,
    'kidspace': KidspaceScraper,
    'griffith_observatory': GriffithObservatoryScraper,
    'columbia_space_center': ColumbiaSpaceCenterScraper,
    'ucla_music': UCLAMusicScraper,
    'cap_ucla': CAPUCLAScraper,
    'lacma': LACMAScraper,
    'ucla_film_archive': UCLAFilmArchiveScraper,
    'redcat': RedcatScraper,
    'academy_museum': AcademyMuseumScraper,
    'moca': MOCAScraper,
    'the_broad': TheBroadScraper,
    'caam': CAAMScraper,
    'lucas_museum': LucasMuseumScraper,
    'janm': JANMScraper,
    'autry': AutryScraper,
    'nhm': NaturalHistoryMuseumScraper,
    'la_brea_tar_pits': LaBreaTarPitsScraper,
    'grammy_museum': GrammyMuseumScraper,
    'la_plaza': LAPlazaScraper,
    'venice_beach': VeniceBeachScraper,
    'weho': WestHollywoodScraper,
    'visit_weho': VisitWestHollywoodScraper,
    'culver_city': CulverCityScraper,
    'meetup': MeetupScraper,
    'venice_west': VeniceWestScraper,
    'winston_house': WinstonHouseScraper,
    'westside_comedy': WestsideComedyScraper,
    'comedy_store': ComedyStoreScraper,
    'hollywood_improv': HollywoodImprovScraper,
    'laugh_factory': LaughFactoryScraper,
    'groundlings': GroundlingsScraper,
    'townhouse_venice': TownhouseVeniceScraper,
    'soraya_jazz': SorayaJazzScraper,
    'jazz_salon': JazzSalonScraper,
    'zebulon': ZebulonScraper,
    'the_roxy': TheRoxyScraper,
    'el_rey_theatre': ElReyTheatreScraper,
    'fonda_theatre': FondaTheatreScraper,
    'the_novo': TheNovoScraper,
    'saban_theatre': SabanTheatreScraper,
    'the_mint': TheMintScraper,
    'blue_note_la': BlueNoteLAScraper,
    'catalina_jazz_club': CatalinaJazzClubScraper,
    'session_room': SessionRoomScraper,
    'harvelles': HarvellesScraper,
    'troubadour': TroubadourScraper,
    'teragram_ballroom': TeragramBallroomScraper,
    'rockhouse_1720': Rockhouse1720Scraper,
    'permanent_records_roadhouse': PermanentRecordsRoadhouseScraper,
    'kulaks_woodshed': KulaksWoodshedScraper,
    'jazz_bakery': JazzBakeryScraper,
    'sofitel_riviera31': SofitelRiviera31Scraper,
    'georgian_room': GeorgianRoomScraper,
    'casa_del_mar': CasaDelMarScraper,
    'culver_hotel_jazz': CulverHotelJazzScraper,
    'vatmh': VATMHScraper,
    'aviator_nation': AviatorNationScraper,
    'aviator_dreamland': AviatorDreamlandScraper,
    'gnarwhal': GnarwhalScraper,
    'penmar': PenmarScraper,
    'itk_la': ITKLAScraper,
    'nerd_nite': NerdNiteScraper,
    'resident_advisor': ResidentAdvisorScraper,
    'io_music_academy': IOMusicAcademyScraper,
    'iic_la': IICLAScraper,
    'afdela': AFdelaScraper,
    'raymond_kabbaz': RaymondKabbazScraper,
    'ucla_botanical': UCLABotanicalScraper,
    'parks_ca': ParksCaliforniaScraper,
    'macaroni_kid': MacaroniKidSantaMonicaScraper,
    'santa_monica_place': SantaMonicaPlaceScraper,
    'westfield_century_city': WestfieldCenturyCityScraper,
    'the_grove': TheGroveScraper,
    'runway_playa_vista': RunwayPlayaVistaScraper,
    'la_audubon': LAAudubonScraper,
    'treepeople': TreePeopleScraper,
    'kinn': KinnScraper,
    'casual_creative': CasualCreativeScraper,
    'latechevents': LATechEventsScraper,
    'beyond_baroque': BeyondBaroqueScraper,
    'apero_francophone': AperoFrancophoneScraper,
    'aero_theater': AeroTheaterScraper,
    'egyptian_theatre': EgyptianTheatreScraper,
    'los_feliz_3': LosFeliz3Scraper,
    'vidiots': VidiotsScraper,
    'brain_dead_studios': BrainDeadStudiosScraper,
    'new_beverly': NewBeverlyScraper,
    'laemmle_monica': LaemmleMonicaScraper,
    'mudwtr': MudWtrScraper,
    'bowers_museum': BowersScraper,
    'getty_center': GettyCenterScraper,
    'grateful_giraffes': GratefulGiraffesScraper,
    'getty_villa': GettyVillaScraper,
    'skirball': SkirballScraper,
    'museum_of_tolerance': MuseumOfToleranceScraper,
    'holocaust_museum_la': HolocaustMuseumLAScraper,
    'craft_contemporary': CraftContemporaryScraper,
    'venice_heritage_museum': VeniceHeritageMuseumScraper,
    'heal_the_bay': HealTheBayScraper,
    'geffen_playhouse': GeffenPlayhouseScraper,
    'smplayhouse': SantaMonicaPlayhouseScraper,
    'electric_lodge': ElectricLodgeScraper,
    'ucla_tft': UCLATheaterFilmTVScraper,
    'odyssey_theatre': OdysseyTheatreScraper,
    'actors_gang': ActorsGangScraper,
    'kentwood_players': KentwoodPlayersScraper,
    'theatre_40': Theatre40Scraper,
    'pacific_resident_theatre': PacificResidentTheatreScraper,
    'theatre_palisades': TheatrePalisadesScraper,
    'broad_stage': BroadStageScraper,
    'the_wallis': TheWallisScraper,
    'sam_first': SamFirstScraper,
    'vibrato': VibratoScraper,
    'lighthouse_cafe': LighthouseCafeScraper,
    'highways': HighwaysScraper,
    'pepperdine_arts': PepperdineArtsScraper,
    'nuart_theatre': NuartTheatreScraper,
    'mccabes': McCabesScraper,
    'lodge_room': LodgeRoomScraper,
    'bellwether': BellwetherScraper,
    'the_smell': TheSmellScraper,
    'prs_la': PhilosophicalResearchSocietyScraper,
    'world_stage': WorldStageScraper,
    'birds_of_a_feather': BirdsOfAFeatherScraper,
    'mayflower_club': MayflowerClubScraper,
    'cicada_club': CicadaClubScraper,
    'monday_evening_concerts': MondayEveningConcertsScraper,
    'bergamot_station': BergamotStationScraper,
    'sparc': SparcScraper,
    'peter_fetterman': PeterFettermanGalleryScraper,
    'marshall_gallery': MarshallGalleryScraper,
    'rosegallery': RoseGalleryScraper,
    'philip_martin': PhilipMartinGalleryScraper,
    'marc_selwyn': MarcSelwynFineArtScraper,
    'roberts_projects': RobertsProjectsScraper,
    'fahey_klein': FaheyKleinGalleryScraper,
    'david_kordansky': DavidKordanskyGalleryScraper,
    'regen_projects': RegenProjectsScraper,
    'louis_stern': LouisSternFineArtsScraper,
    'matthew_marks': MatthewMarksGalleryScraper,
    'karma_gallery': KarmaGalleryScraper,
    'spruth_magers': SpruethMagersGalleryScraper,
    'nuart_gallery': NuartGalleryScraper,
    'fowler_museum': FowlerMuseumScraper,
    'sm_farmers_market': SantaMonicaFarmersMarketScraper,
    'william_turner': WilliamTurnerScraper,
    'la_louver': LALouverScraper,
    'mak_center': MakCenterScraper,
    'venice_arts': VeniceArtsScraper,
    'laband_gallery': LabandGalleryScraper,
    'richard_heller': RichardHellerGalleryScraper,
    'craig_krull': CraigKrullGalleryScraper,
    'sounds_like_la': SoundsLikeLAScraper,
    'the_crow': TheCrowScraper,
    'brightside': BrightsideScraper,
    'old_town_music_hall': OldTownMusicHallScraper,
    'tripp': TrippScraper,
    'la_puglia': LaPugliaScraper,
    'recreation_cafe': RecreationCafeScraper,
    'victorian': VictorianScraper,
    'papille_gustative': PapilleGustativeScraper,
    'jamesons_pub': JamesonsPubScraper,
    'arcana_books': ArcanaBooksScraper,
    'village_well': VillageWellScraper,
    'lacounty_library': LACountyLibraryScraper,
    'beverly_hills_city': BeverlyHillsScraper,
    'inglewood_city': InglewoodScraper,
    'malibu_city': MalibuScraper,
    'shore_hotel': ShoreHotelScraper,
    'fairmont_miramar': FairmontMiramarScraper,
    'smdp': SMDPScraper,
    'downtown_sm': DowntownSMScraper,
    'bungalow_sm': BungalowSMScraper,
    'unlikely_collaborators': UnlikelyCollaboratorsScraper,
    'losangelesfunevents': LosAngelesFunEventsScraper,
    'corner_door': CornerDoorScraper,
    'boulevard_music': BoulevardMusicScraper,
    'culver_steps': CulverStepsScraper,
    'venice_book_club': VeniceBookClubScraper,
    'zinque': ZinqueScraper,
    'crashspace': CrashSpaceScraper,
    'anima_mundi': AnimaMundiScraper,
    'practical_philosophy': PracticalPhilosophyClubScraper,
    'europeans_mingle': EuropeansMingleScraper,
    'social_lingo_la': SocialLingoLAScraper,
    'silicon_beach_locals': SiliconBeachLocalsScraper,
    'la_social_meetup': MeetupGroupRxiwtjjqScraper,
    'carlson_park': CarlsonParkScraper,
    'one_hotel_weho': OneHotelWeHoScraper,
    'hotel_june': HotelJuneScraper,
    'hollywood_roosevelt': HollywoodRooseveltScraper,
    'bodega_wine_bar': BodegaWineBarScraper,
    'vino_y_vinyl': VinoYVinylScraper,
    'arts_2220': Arts2220Scraper,
    'ica_la': ICALAScraper,
    'armory_arts': ArmoryArtsScraper,
    'charlie_james': CharlieJamesGalleryScraper,
    'one_archives': OneArchivesScraper,
    'lace': LACEScraper,
    'corey_helford': CoreyHelfordGalleryScraper,
    'giant_robot': GiantRobotScraper,
    'tag_gallery': TAGGalleryScraper,
    'shoshana_wayne': ShoshanaWayneScraper,
    'dataland': DatalandScraper,
    'marciano': MarcianoArtFoundationScraper,
    'the_brick': TheBrickScraper,
    'human_resources': HumanResourcesScraper,
    'coaxial_arts': CoaxialArtsScraper,
    'fulcrum_arts': FulcrumArtsScraper,
    'musichead': MusicheadGalleryScraper,
    'vielmetter': VielmetterScraper,
    'night_gallery': NightGalleryScraper,
    'francois_ghebaly': GhebalyScraper,
    'nicodim': NicodimScraper,
    'luis_de_jesus': LuisDeJesusScraper,
    'wilding_cran': WildingCranScraper,
    'clockshop': ClockshopScraper,
    'gallery_platform': GalleryPlatformScraper,
}


def get_enabled_scraper_names() -> List[str]:
    """Return registry keys enabled in config.EVENT_SOURCES."""
    return [
        name for name in SCRAPER_MAP
        if config.EVENT_SOURCES.get(name, {}).get('enabled', False)
    ]


def instantiate_scrapers(scraper_names: List[str]) -> List:
    """Instantiate scrapers from a list of registry names."""
    return [SCRAPER_MAP[name]() for name in scraper_names]


def instantiate_enabled_scrapers() -> List:
    """Instantiate all configured and enabled scrapers."""
    return instantiate_scrapers(get_enabled_scraper_names())
