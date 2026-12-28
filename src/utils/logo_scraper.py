"""
Utility to scrape and cache source logos.
"""
import requests
from bs4 import BeautifulSoup
from pathlib import Path
from typing import Optional, Dict
import hashlib
import logging
import re

logger = logging.getLogger(__name__)



# Leading bytes of the image formats a logo can arrive in. Checked instead of
# the Content-Type header, which some sites get wrong in both directions.
# ICO is here because favicons are a common fallback and browsers render them.
_IMAGE_SIGNATURES = (
    b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff', b'GIF87a', b'GIF89a', b'\x00\x00\x01\x00',
)
_SVG_TAG = re.compile(rb'<svg[\s>]', re.IGNORECASE)


def looks_like_image(data: bytes) -> bool:
    """True if data is a PNG, JPEG, GIF, ICO, WebP or SVG image.

    Several cached logos turned out to be HTML error pages or empty files,
    saved because the download took any 200 response at face value. They
    rendered as broken images on every card from that source.
    """
    if not isinstance(data, (bytes, bytearray)):
        return False
    if data.startswith(_IMAGE_SIGNATURES):
        return True
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return True
    head = data[:1024].lstrip()
    return head.startswith((b'<svg', b'<?xml')) and bool(_SVG_TAG.search(data[:4096]))

def logo_basename(source: str) -> str:
    """File name (without extension) for a source's logo. Leaves out characters
    that break its URL: a browser reads the backslash in "MUD\\WTR" as a slash."""
    return re.sub(r'[\\/:?#%*"<>|]', '', source.lower().replace(' ', '_'))


class LogoScraper:
    """
    Scraper for source logos.

    When adding a new event source/scraper:
    1. Add the source's base URL to SOURCE_URLS below
    2. Add a fallback logo URL to FALLBACK_LOGOS below
    3. Run: micromamba run -n la python migrate_logos.py
    4. Verify: micromamba run -n la python check_missing_logos.py

    See docs/LOGO_MANAGEMENT.md for detailed instructions.
    """

    # Mapping of source names to their base URLs
    SOURCE_URLS = {
        'Santa Monica': 'https://www.santamonica.gov',
        'Timeout LA': 'https://www.timeout.com',
        'KCRW': 'https://www.kcrw.com',
        'Discover LA': 'https://www.discoverlosangeles.com',
        'Meetup': 'https://www.meetup.com',
        'Eventbrite': 'https://www.eventbrite.com',
        "M.I.'s Westside Comedy Theater": 'https://westsidecomedy.com',
        'Resident Advisor': 'https://ra.co',
        'IO Music Academy LA': 'https://www.iomusic.academy',
        'The Venice West': 'https://thevenicewest.com',
        'LAist': 'https://laist.com',
        'Nerd Nite LA': 'https://losangeles.nerdnite.com',
        'Aviator Nation': 'https://www.aviatornation.com',
        'Gnarwhal Coffee': 'https://www.gnarwhal.com',
        'ITK LA': 'https://itk.la',
        'The Penmar': 'https://thepenmar.com',
        'Winston House': 'https://www.winstonhouse.com',
        'IIC Los Angeles': 'https://iiclosangeles.esteri.it',
        'AFdela': 'https://afdela.org',
        'California State Parks': 'https://www.parks.ca.gov',
        'Théâtre Raymond Kabbaz': 'https://theatreraymonkabbaz.com',
        'UCLA Mathias Botanical Garden': 'https://botgard.ucla.edu',
        'KINN': 'https://luma.com/KINNevents',
        'LA Tech Events': 'https://luma.com/latechevents',
        'Apero Francophone': 'https://www.eventbrite.com/o/apero-francophone-de-los-angeles-59137584493',
        'UCLA': 'https://community.ucla.edu',
        'UCLA Design Media Arts': 'https://www.design.ucla.edu',
        'Hammer Museum': 'https://hammer.ucla.edu',
        'LACMA': 'https://www.lacma.org',
        'Venice Beach Events': 'https://www.visitveniceca.com',
        'West Hollywood': 'https://www.weho.org',
        'Culver City': 'https://www.culvercity.gov',
        'MUD\\WTR :gather': 'https://www.mudwtrgather.com',
        'Brightside California Kitchen': 'https://brightsidecaliforniakitchen.com',
        'Sounds Like LA': 'https://soundslikela.org',
        'Beyond Baroque': 'https://www.beyondbaroque.org',
        'Tripp': 'https://www.tripsantamonica.com',
        'The Victorian': 'https://www.thevictorian.com',
        'Papille Gustative': 'https://papillegustativela.com',
        'Recreation Cafe': 'https://www.recreation.cafe',
        'Jamesons Pub': 'https://santamonica.jamesonsirishpub.com',
        'Visit Santa Monica': 'https://www.santamonica.com',
        'Arcana Books': 'https://www.arcanabooks.com',
        'Skirball Cultural Center': 'https://www.skirball.org',
        'The Broad Stage': 'https://www.broadstage.org',
        'Nuart Theatre': 'https://www.landmarktheatres.com',
        'Shore Hotel': 'https://www.shorehotel.com',
        'Fairmont Miramar': 'https://www.fairmont-miramar.com',
        'Santa Monica Daily Press': 'https://www.smdp.com',
        'Downtown Santa Monica': 'https://downtownsm.com',
        'The Bungalow Santa Monica': 'https://thebungalow.com',
        "McCabe's Guitar Shop": 'https://www.mccabes.com',
        'Bergamot Station Arts Center': 'https://www.bergamotstation.com',
        'William Turner Gallery': 'https://www.williamturnergallery.com',
        # Richard Heller Gallery and Craig Krull Gallery are deliberately absent:
        # a page scrape would pick Krull's storefront photo (og:image), so both
        # are pinned to their curated logos in FALLBACK_LOGOS instead.
        'Aviator Nation Dreamland': 'https://www.aviatornation.com',
        'UCLA Fowler Museum': 'https://www.fowler.ucla.edu',
        'Getty Center': 'https://www.getty.edu',
        'Getty Villa': 'https://www.getty.edu/villa',
        'Old Town Music Hall': 'https://www.oldtownmusichall.org',
        'Geffen Playhouse': 'https://geffenplayhouse.org',
        'La Puglia': 'https://www.lapugliasm.com',
        'Santa Monica Farmers Markets': 'https://www.smgov.net/portals/farmersmarket/',
        'Unlikely Collaborators': 'https://www.salons.unlikelycollaborators.com',
        'Boulevard Music': 'https://www.boulevardmusic.com',
        # Philosophical Research Society, The World Stage and Monday Evening
        # Concerts are deliberately absent: a header scrape would run first and
        # pick the wrong image, so each is pinned to its curated logo in
        # FALLBACK_LOGOS instead.
        # The Culver Steps is deliberately absent: its header wordmark is white
        # on transparent (it sits over a dark hero) and renders invisible on the
        # cards, so it is pinned to its gold "C" mark in FALLBACK_LOGOS instead.
        # Leaving it out of SOURCE_URLS is what stops scraping from winning.
    }

    # Known logo URLs (fallback if scraping fails)
    FALLBACK_LOGOS = {
        'Santa Monica': 'https://www.santamonica.gov/SantaMonica.Gov.Theme/Images/LogoStacked.svg',
        'Timeout LA': 'https://media.timeout.com/images/105686275/image.jpg',
        'KCRW': 'https://images.ctfassets.net/2658fe8gbo8o/4ihQCzOkflDXnbaITo07yM/efa81104badd9a9e4dc8d3cdbd092f32/kcrw-logo.png',
        'Discover LA': 'https://assets.simpleviewinc.com/simpleview/image/upload/c_fill,f_avif,g_xy_center,h_640,q_65,w_640,x_2250,y_1500/v1/clients/losangeles/discoverla_logo_social_f04983de-c052-47e0-80c5-d6b8039c2add.jpg',
        'Meetup': 'https://secure.meetupstatic.com/next/images/shared/online_events.svg?w=640',
        'Eventbrite': 'https://cdn.evbstatic.com/s3-build/fe/build/images/eblogo_white.72eb78bc.svg',
        "M.I.'s Westside Comedy Theater": 'https://westsidecomedy.com/wp-content/uploads/2025/03/WSC-logo.png',
        'Townhouse & Del Monte': 'https://dice-media.imgix.net/attachments/2024-12-09/334163d4-e394-4536-843f-9c099fbc958a.jpg?rect=0%2C0%2C1470%2C1470&w=256',
        'Jazz at The Soraya': 'https://thesoraya.org/themes/childtheme/static/favicon/apple-touch-icon.png',
        'The Jazz Salon': 'https://static.wixstatic.com/media/60a318_1cd130674cb7459ba0e595e4216eb661%7Emv2.png/v1/fill/w_192%2Ch_192%2Clg_1%2Cusm_0.66_1.00_0.01/60a318_1cd130674cb7459ba0e595e4216eb661%7Emv2.png',
        'Zebulon': 'https://dice-media.imgix.net/attachments/2021-03-18/9a27338f-1fc4-41be-8bfb-64ad9ab04f53.jpg?rect=0%2C8%2C386%2C386&w=256',
        'The Roxy': 'https://aegwebprod.blob.core.windows.net/content/logo_images/455/cy3TtR1YqJFWdWXqKv34TWJkK2zV6qvsI0xNwCRS.png',
        'El Rey Theatre': 'https://aegwebprod.blob.core.windows.net/content/logo_images/660/Quf94JywoVb82aYnrmhklvQBQHsCsZ2mt0jfZGZ3.png',
        'Fonda Theatre': 'https://aegwebprod.blob.core.windows.net/content/logo_images/501/vQBK7aqmzxlADbnRG2OkVLYj8j18TrOwkX41vETn.png',
        'The Novo': 'https://aegwebprod.blob.core.windows.net/content/logo_images/766/MfHqPBOgdytq01JApXbeRxx5bCPhRORn634zWqPO.png',
        'The Mint': 'https://themintla.com/wp-content/uploads/2024/04/cropped-MintMini-512-x-512-px-192x192.png',
        'Catalina Jazz Club': 'https://catalinajazzclub.com/wp-content/uploads/2022/12/cjc_logo-1.png',  # resized copy committed
        'Blue Note Los Angeles': 'https://www.bluenotejazz.com/la/wp-content/uploads/sites/16/2024/10/cropped-fav-192x192.png',
        'The Session Room': 'https://sessionroom.co/static/images/web/logo_nav.png?v=3',
        "Harvelle's": 'https://files.seatengine.com/styles/logos/435/original/logo.png?1631247224',
        'Jazz Bakery': 'https://www.jazzbakery.org/cms/wp-content/uploads/2025/08/cropped-favicon-192x192.jpg',
        'Sofitel Riviera 31': 'https://www.sofitel-los-angeles.com/wp-content/themes/sofitel-template/images/favicon/apple-touch-icon-180x180.png',
        'Georgian Room': 'https://thegeorgian-cdn.zambezimarketing.io/assets/files/1/favicon-96x96.png',
        'Hotel Casa del Mar': 'https://s3.amazonaws.com/uploads.edwardthomasco.com/uploads/sites/2/2024/12/11095718/Casa_Logo_Teal_TextOnly.svg',
        # The hotel's own wordmark is white on transparent (invisible on cards),
        # so static/logos/culver_hotel_jazz.svg is that same SVG recoloured dark
        # and committed; download_logo uses the committed file before this URL.
        'Culver Hotel Jazz': 'https://www.culverhotel.com/assets/svg/culver-hotel-logo.svg',
        'Villa Aurora & Thomas Mann House': 'https://www.vatmh.org/files/theme/img/vatmh-mob.svg',
        'Resident Advisor': 'https://ra.co/images/logos/ra-logo.svg',
        'The Venice West': 'https://cdn.prod.website-files.com/67520e05423749e937df7101/6758e7e1b4d718be007546e4_Venice-wht-500.png',
        'LAist': 'https://scpr.brightspotcdn.com/3d/90/a00620904650ba75eb573b46106b/laistlogo-black.svg',
        'Nerd Nite LA': 'https://nerdnite.com/wp-content/themes/nerdnite/assets/images/nn-logo.svg',
        'The Comedy Store': 'https://thecomedystore.com/favicon/apple-touch-icon.png',
        'Hollywood Improv': 'https://improv.com/wp-content/themes/improv-combined/logo-red-notag.svg',
        'Laugh Factory Hollywood': 'https://www.laughfactory.com/apple-touch-icon.png',
        'The Groundlings': 'https://groundlings.com/img/containers/main/cropuntitled-%282000-x-2000-px%29.png/0078b3a9815080870c9bb13edffa04c6/cropuntitled-%282000-x-2000-px%29.png',
        'Aviator Nation': 'https://cdn.shopify.com/s/files/1/1149/5724/files/AVN_VIP_V5.png',
        'Gnarwhal Coffee': 'https://www.gnarwhal.com/logo.png',
        'ITK LA': 'https://itk.la/ITK-logo.png',
        'The Penmar': 'https://thepenmar.com/logo.png',
        'Winston House': 'https://www.winstonhouse.com/logo.png',
        'IIC Los Angeles': 'https://iiclosangeles.esteri.it/logo.png',
        'AFdela': 'https://www.afdela.org/wp-content/uploads/2020/03/website-logo2020.png',
        'California State Parks': 'https://www.parks.ca.gov/img/content/ParksLogo.png',
        'Macaroni Kid Santa Monica': 'https://santamonica.macaronikid.com/assets/img/logo-2021.png',
        'Santa Monica Place': 'https://images.squarespace-cdn.com/content/v1/67d8a0b6ad7dd9289773d4f7/8fa5017a-d507-4437-91cc-49fdb8709911/Santa-Monica-Place---Blue-Logo.png',
        'Westfield Century City': 'https://assets.westfield.com/images/57001l05agvi/1EVIAlFWCeBAyoxW5QEIoq/e2d2fe272bc0965c5a353987b801bdee/Favicon-Apple-Touch-Icon_cfykpr.png',
        'The Grove': 'https://thegrovela.com/wp-content/themes/caruso-retail/assets/img/favicons/grovela/apple-touch-icon.png',
        'RUNWAY Playa Vista': 'https://images.squarespace-cdn.com/content/v1/5efd0b1385c9d1746e65fed1/cc7fc660-710b-4301-9839-39a78e2c3a50/RW_LOGO_BLACK.png?format=300w',
        'LA Audubon': 'https://images.squarespace-cdn.com/content/v1/5c0dc82225bf0243064f21a9/1549067563357-RNWNNHCM8K6ENWH7TU8F/2007-LAAS-Logo-cmyk.jpg?format=300w',
        'TreePeople': 'https://treepeople.org/wp-content/uploads/2024/03/cropped-TreePeople_2024_Green_Mark_RGB_512x512-192x192.png',
        'Théâtre Raymond Kabbaz': 'https://images.squarespace-cdn.com/content/v1/68484ef7a2c3c851600f4307/6dfad1be-3a49-453f-96eb-146a2291958a/logo-noir-sansfond.png',
        'UCLA Mathias Botanical Garden': 'https://sites.lifesci.ucla.edu/botgard/wp-content/uploads/sites/120/2024/01/UCLA_MBG_Logo_UCLAalt_RGB-1030x265.png',
        'KINN': 'https://images.lumacdn.com/calendars/ba/19c73f3c-4578-4fac-83ee-947fd4a62beb',
        'LA Tech Events': 'https://images.lumacdn.com/calendars/ba/40aabdcc-fc58-41e9-ad11-34ed6fecb30a',
        'Apero Francophone': 'https://img.evbuc.com/https%3A%2F%2Fcdn.evbuc.com%2Fimages%2F789199169%2F147203442267%2F1%2Foriginal.20240613-175946?auto=format%2Ccompress&q=75&sharp=10&s=013e5c242fa306aeee088837cd6377f3',
        'UCLA': 'https://newsroom.ucla.edu/file?fid=58a741882cfac20c4a08ef0b',
        'UCLA Design Media Arts': 'https://www.design.ucla.edu/assets/android-icon-192x192.png',
        'Village Well Books & Coffee': 'https://cdn1.bookmanager.com/i/9916539/logo_navbar.png?mtime=1587316814',
        'LA County Library': 'https://static.libnet.info/images/editor/lacountylibrary/LACseal.png',
        'City of Beverly Hills': 'https://www.beverlyhills.org/ImageRepository/Document?documentID=5664',
        'City of Inglewood': 'https://www.cityofinglewood.org/ImageRepository/Document?documentID=17414',
        'City of Malibu': 'https://www.malibucity.org/ImageRepository/Document?documentID=15691',
        'Hammer Museum': 'https://hammer.ucla.edu/sites/default/files/logo_0.png',
        'Wende Museum': 'https://wendemuseum.org/wp-content/themes/wende2024/images/favicon/android-chrome-256x256.png',
        'MOLAA': 'https://images.squarespace-cdn.com/content/v1/59b9c2b7d2b8570174037c16/dcafa23f-802d-428d-afe2-4be0e662fe74/favicon.ico',
        'Long Beach Museum of Art': 'https://www.lbma.org/pgs/build/img/icons/generated-icons/apple-icon-180x180.png',
        'Kidspace Museum': 'https://kidspacemuseum.org/wp-content/themes/kidspace/_/icons/apple-touch-icon.png',
        'Griffith Observatory': 'https://griffithobservatory.lacity.gov/wp-content/themes/griffith/images/favicon.png',
        'Columbia Memorial Space Center': 'https://images.squarespace-cdn.com/content/v1/5a5bf940d74cff4287d5d679/1541267951842-8U065T1PGAGHR41YUIN9/favicon.ico',
        'UCLA School of Music': 'https://schoolofmusic.ucla.edu/app/uploads/2018/08/cropped-site-icon-300x300.png',
        'CAP UCLA': 'https://cap.ucla.edu/themes/custom/cap/logo.svg',
        'LACMA': 'https://www.lacma.org/themes/custom/lacma_d8/logo.svg',
        'UCLA Film & Television Archive': 'https://www.cinema.ucla.edu/icon-ucla-favicon.svg',
        'REDCAT': 'https://web.archive.org/web/2024im_/https://redcat.org/themes/custom/redcat/static/favicon.png',
        'Academy Museum': 'https://www.academymuseum.org/apple-touch-icon.png',
        'MOCA': 'https://www.moca.org/favicon/apple-touch-icon.png',
        'The Broad': 'https://www.thebroad.org/themes/custom/broad/images/favicons/apple-touch-icon.png',
        'California African American Museum': 'https://caamuseum.org/static/favicon.png',
        'Lucas Museum': 'https://lucasmuseum.org/apple-touch-icon.png',
        'Japanese American National Museum': 'https://www.janm.org/themes/custom/bootstrap_ui/logo.svg',
        'The Autry': 'https://theautry.org/themes/custom/autry/images/logo-2025/Autry2025_r1v1_app_thumbnail.jpg',
        'Natural History Museum': 'https://nhm.org/themes/custom/nhmla_theme/assets/dist/favicons/nhm/apple-touch-icon-120x120.png',
        'La Brea Tar Pits': 'https://tarpits.org/themes/custom/nhmla_theme/assets/dist/favicons/tarpits/apple-touch-icon-120x120.png',
        'GRAMMY Museum': 'https://cdn.grammymuseum.org/wp-content/uploads/2024/07/09171608/cropped-cropped-grammy-favicon-512-32x32-1-192x192.png',
        'LA Plaza de Cultura y Artes': 'https://lapca.org/wp-content/uploads/2025/01/Plaza-favicon.png',
        'Venice Beach Events': 'https://www.visitveniceca.com/wp-content/uploads/2021/03/venice-logo.png',
        'West Hollywood': 'https://www.weho.org/Home/ShowPublishedImage/6958/637444285636730000',
        'Visit West Hollywood': 'https://www.visitwesthollywood.com/wp-content/uploads/2026/02/cropped-WeHo_Logo_Small_Black-300x300.png',
        'Culver City': 'https://www.culvercity.gov/files/assets/public/v/1/images/culver-city-logo.png',
        'MUD\\WTR :gather': 'https://images.squarespace-cdn.com/content/v1/655100b54c023d4139e41375/7f13fce4-ed7a-4844-a017-d5a1153bd5dc/gather-logo.png',
        'Brightside California Kitchen': 'https://static.spotapps.co/website_images/ab_websites/19630_website_v1/logo.png',
        'Sounds Like LA': 'https://soundslikela.org/wp-content/uploads/2024/06/logo-SLL-RGB.svg',
        'The Crow': 'https://images.squarespace-cdn.com/content/v1/623892e6ffda2e62858c7af3/97215e33-283b-4f82-b0f3-80e0e3cc5435/black.png?format=300w',
        'Beyond Baroque': 'https://www.beyondbaroque.org/images/Logo%20for%20new%20website%20copy.jpg',
        'Tripp': 'https://static.wixstatic.com/media/b1ebb4_8d9e8e4c1caa4e4c9f8d8e4c1caa4e4c~mv2.png',
        'The Victorian': 'https://static.wixstatic.com/media/60d1c0_981c8cc2eca6480eb4ce978bc9c58db6~mv2.png/v1/fill/w_314,h_184,al_c,q_85,usm_0.66_1.00_0.01,enc_avif,quality_auto/vic-logo_bw-SM-1.png',
        'Papille Gustative': 'https://static.spotapps.co/website_images/ab_websites/72211_website/logo.png',
        'Recreation Cafe': 'https://images.squarespace-cdn.com/content/v1/62c3a4bf2c1e2e57e6b0be39/8c2a7d45-7e0f-4c82-8a4c-4ba95a3f4c4d/recreation-cafe-logo.png',
        'Jamesons Pub': 'https://static.spotapps.co/web/santamonica--jamesonsirishpub--com/custom/logo.png',
        'Visit Santa Monica': 'https://www.santamonica.com/wp-content/themes/visit-santa-monica/assets/images/logo.svg',
        'Arcana Books': 'https://www.arcanabooks.com/s/img/logo.png',
        'Skirball Cultural Center': 'https://www.skirball.org/themes/custom/skirball/favicon.ico',
        'Museum of Tolerance': 'https://museumoftolerance.com/hubfs/MOT_Favicon.png',
        'Holocaust Museum LA': 'https://static.wixstatic.com/media/47a64c_9ae1b7ab5db84dccbf5c26ba4edd3261~mv2.jpg/v1/fill/w_192,h_192,lg_1,usm_0.66_1.00_0.01/47a64c_9ae1b7ab5db84dccbf5c26ba4edd3261~mv2.jpg',
        'Craft Contemporary': 'https://www.craftcontemporary.org/wp-content/uploads/2026/02/cropped-cc-logo-scaled-1-192x192.png',
        'Venice Heritage Museum': 'https://images.squarespace-cdn.com/content/v1/6887f5a284be9b48f341a571/d7ba2af5-780a-43d4-9e30-9281d4072e1b/favicon.ico?format=100w',
        'Heal the Bay': 'https://healthebay.org/wp-content/themes/healthebay/images/healthebay.png',
        'The Broad Stage': 'https://broadstage.org/media/i0kdq3nu/broadstage_logo_horizontal_purple_rgb.png',
        'The Wallis': 'https://thewallis.org/storage/setting_photo/thewallis/1c2ec1fc9ecbd23b665c5f9e77c42894269a497b.webp',
        'Sam First': 'https://static.wixstatic.com/media/cb3a04_a045a1c296524db3ac9420fe42379746~mv2.png/v1/fill/w_192,h_192,lg_1,usm_0.66_1.00_0.01/cb3a04_a045a1c296524db3ac9420fe42379746~mv2.png',
        'Vibrato Grill Jazz': 'https://images.squarespace-cdn.com/content/v1/5f8c8fac18720a0179e319eb/1605508787517-6T9ASKH94AAI6XONCBSE/favicon.ico?format=300w',
        'The Lighthouse Cafe': 'https://images.squarespace-cdn.com/content/v1/5bd4e5708dfc8cb34346c68b/1548466403393-XU9UROZMXV5TS1AWBEKC/logo.png?format=300w',
        'Highways Performance Space': 'https://static.wixstatic.com/media/33eb33_492674ab4c43418e806976374978ac8f~mv2.png/v1/fill/w_192,h_192,lg_1,usm_0.66_1.00_0.01/33eb33_492674ab4c43418e806976374978ac8f~mv2.png',
        'Pepperdine Center for the Arts': 'https://arts.pepperdine.edu/images/cfa-logo.svg',
        'Nuart Theatre': 'https://www.landmarktheatres.com/apple-touch-icon.png',
        'Egyptian Theatre': 'https://assets.americancinematheque.com/wp-content/uploads/2020/12/23013035/ac_logo_primary_stacked_black.svg',
        'Los Feliz 3': 'https://assets.americancinematheque.com/wp-content/uploads/2020/12/23013035/ac_logo_primary_stacked_black.svg',
        'Vidiots': 'https://s3.amazonaws.com/nightjarprod/content/uploads/sites/249/2022/11/15095521/Vidiots-Logo-updated1.png',
        'Brain Dead Studios': 'https://s3.amazonaws.com/nightjarprod/content/uploads/sites/189/2024/01/29104054/cropped-Brain-Dead-favricon-192x192.png',
        'New Beverly Cinema': 'https://thenewbev.com/wp-content/themes/newbeverly/assets/images/site-logo.png',
        'Santa Monica Daily Press': 'https://storage.ghost.io/c/55/9f/559f9abc-8372-4a2e-8c2d-27386da4e363/content/images/2025/07/SMDP-new-logo-300x128-1-1.webp',
        'The Bungalow Santa Monica': 'https://thebungalow.com/wp-content/uploads/2025/06/logo-santa-monica.svg',
        "McCabe's Guitar Shop": 'https://www.mccabes.com/wp-content/uploads/McCabes-Logo-web.jpg',
        'Philosophical Research Society': 'https://www.prs.org/uploads/1/0/8/6/108601435/published/prsoriginals.png',
        'The World Stage': 'https://www.theworldstage.org/images/mainlogo.png',
        'Troubadour': 'https://www.troubadour.com/assets/production/5d576a468b/images/logo.png',
        'Teragram Ballroom': 'https://teragramballroom.com/wp-content/uploads/2024/09/teragramlogolight2-2048x500-1.jpg',
        '1720': 'https://1720.la/wp-content/uploads/2021/07/1720-Logo-Black-Top-300x46.png',
        'Permanent Records Roadhouse': 'http://roadhouse.permanentrecordsla.com/upcoming.jpeg',
        "Kulak's Woodshed": 'https://kulakswoodshed.com/wp-content/uploads/2023/03/kulaks-logo-300x171.png',
        'Birds of a Feather Jazz Lounge': 'https://static.wixstatic.com/media/07eee1_517074553f1f474abc3fa105f053bb35~mv2.png/v1/fill/w_200,h_205,al_c,q_85,usm_0.66_1.00_0.01/07eee1_517074553f1f474abc3fa105f053bb35~mv2.png',
        'The Mayflower Club': 'https://mayflowerclub.com/storage/2021/07/MFC-Logo-2021.png',
        'Cicada Club': 'https://static.wixstatic.com/media/526d92_7e788f965df043c39884cdf771fc1709~mv2.png/v1/fill/w_192,h_192,lg_1,usm_0.66_1.00_0.01/526d92_7e788f965df043c39884cdf771fc1709~mv2.png',
        'Monday Evening Concerts': 'https://images.squarespace-cdn.com/content/v1/687ddc46f867b30c9dae6233/1088d7ad-e940-4206-8d9c-82494921ab9d/favicon.ico?format=original',
        'Lodge Room': 'https://www.lodgeroomhlp.com/wp-content/uploads/2021/04/logo-condensed.png',
        'The Bellwether': 'https://thebellwetherla.com/wp-content/uploads/sites/6/2023/05/cropped-TBW_logo_master_RGB_021423_Secondary_Twilightmed-192x192.png',
        'The Smell': 'https://images.squarespace-cdn.com/content/v1/651ce2ca967f580a448e4d46/0a208988-a51c-4fd4-a48f-144875c2416f/Untitled_Artwork+54.png?format=300w',
        'Bergamot Station Arts Center': 'https://bergamotstation.com/wp-content/uploads/2021/01/bergamot-logo.png',
        'SPARC': 'https://sparcinla.org/wp-content/uploads/2026/03/SPARC-50-Logo_web-600x589.webp',
        'Peter Fetterman Gallery': 'https://static-assets.artlogic.net/w_300,c_limit,f_jpg,q_auto/ws-peterfetterman/usr/images/preferences/pfg-logo-2018-white-on-black3.jpg',
        'Marshall Gallery': 'https://static-assets.artlogic.net/w_300,c_limit,f_png,q_auto/ws-marshallcontemporary/usr/images/preferences/marshall_standard_lockup_black-4x.png',
        'ROSEGALLERY': 'https://static-assets.artlogic.net/w_300,c_limit,f_jpg,q_auto/ws-rosegallery/usr/images/preferences/rg-logo-rectangle2.jpg',
        'Philip Martin Gallery': 'https://philipmartingallery.com/usr/images/preferences/facebook3_cen_icon.ico',
        'Marc Selwyn Fine Art': 'https://s3.amazonaws.com/files.collageplatform.com.prod/application/68389252fb89d017a10b3176/ebb200cbde3a8920e911747fa0696076.png',
        'Roberts Projects': 'https://s3.amazonaws.com/files.collageplatform.com.prod/application/5cba1172a5aa2c2c113bee51/953a56fe4b23a93b8a97356af5fa2a4d.png',
        'Fahey Klein Gallery': 'https://s3.amazonaws.com/files.collageplatform.com.prod/application/5769730d87aa2c756368dbf5/8c48331e26475da2a1967c8f128813f6.png',
        'David Kordansky Gallery': 'https://s3.amazonaws.com/files.collageplatform.com.prod/application/675c7754605ea781900ec16e/439ab7620eba4d6f8b8f21cd755e04f5.png',
        'Regen Projects': 'https://s3.amazonaws.com/files.collageplatform.com.prod/application/54522d19cfaf3430698b4568/082b6967949dc603b87fb23c9b3d6e41.png',
        'Louis Stern Fine Arts': 'https://s3.amazonaws.com/files.collageplatform.com.prod/application/6075baa32e3fdb7ad765be72/28501753de2597107a45869f0ae02c62.png',
        'Matthew Marks Gallery': 'https://matthewmarks.com/android-chrome-192x192.png',
        'Karma Gallery': 'https://karmakarma.org/wp-content/uploads/2025/04/KARMA_TEXT-900x236.jpg',
        'Spruth Magers': 'https://spruethmagers.com/files/logo-space-around.svg',
        'Nuart Gallery': 'https://static-assets.artlogic.net/w_300,c_limit,f_png,q_auto/ws-nuart/usr/images/preferences/nuart_gallery_wordmark_logo_black_grey_transparent_background.png',
        'William Turner Gallery': 'https://www.williamturnergallery.com/wp-content/uploads/wtg-logo.png',
        'L.A. Louver': 'https://www.lalouver.com/favicon.ico',
        'MAK Center for Art and Architecture': 'https://images.squarespace-cdn.com/content/v1/6059737e4b8d6e3976d3d5de/7fb55b88-9ad1-4bba-937f-f8226d4a299f/MAKcenter_stacked%402x_trimmed.png?format=300w',
        'Venice Arts': 'https://www.venicearts.org/favicon.ico',
        'Laband Art Gallery': 'https://upload.wikimedia.org/wikipedia/en/thumb/e/e8/Loyola_Marymount_University_logo.png/330px-Loyola_Marymount_University_logo.png',
        'Richard Heller Gallery': 'https://static1.squarespace.com/static/61cdfda3bc8657245c059739/t/61ce0018b40bf008e4ffb8c5/1640890394646/square_logo_400px.png',
        'Craig Krull Gallery': 'https://images.squarespace-cdn.com/content/v1/62b37e8d279a8342e0bc8286/1d538cfb-eb17-4d1d-8222-632d40fbc38d/craigkrullgallery.jpg?format=300w',
        'Aviator Nation Dreamland': 'https://cdn.shopify.com/s/files/1/1149/5724/files/AVN_VIP_V5.png',
        'UCLA Fowler Museum': 'https://www.fowler.ucla.edu/wp-content/themes/fowler-museum/dist/images/fowler-logo.svg',
        'Getty Center': 'https://www.getty.edu/museum/images/content/gettyweblogo.gif',
        'Getty Villa': 'https://www.getty.edu/museum/images/content/gettyweblogo.gif',
        'Old Town Music Hall': 'https://www.oldtownmusichall.org/wp-content/uploads/2021/01/otmh-logo.png',
        'Geffen Playhouse': 'https://geffenplayhouse.org/wp-content/themes/geffen-playhouse/dist/images/logo.svg',
        'Santa Monica Playhouse': 'https://www.santamonicaplayhouse.com/uploads/1/3/8/7/138772230/editor/seal-2x2-600dpi.jpeg?1724281911',
        'Electric Lodge': 'https://static.wixstatic.com/media/7fcf17_fb256769b98446e6b1803ab56c1a5452~mv2.png/v1/fill/w_192,h_192,lg_1,usm_0.66_1.00_0.01/7fcf17_fb256769b98446e6b1803ab56c1a5452~mv2.png',
        'UCLA School of Theater, Film & TV': 'https://www.tft.ucla.edu/app/uploads/2023/04/logo.svg',
        'Odyssey Theatre': 'https://odysseytheatre.com/wp-content/themes/odyssey/images/OdysseyTheatre_logo.svg',
        "The Actors' Gang": 'https://theactorsgang.com/public/theme/favicons/android-chrome-192x192.png',
        'Kentwood Players': 'https://kentwoodplayers.org/favicon.ico',
        'Theatre 40': 'https://theatre40.org/wp-content/uploads/2026/07/favicon-1.png',
        'Pacific Resident Theatre': 'https://pacificresidenttheatre.org/wp-content/uploads/2025/05/cropped-Final_Site_Icon-192x192.png',
        'Theatre Palisades': 'https://theatrepalisades.org/wp-content/uploads/2021/03/cropped-faveicon_blue_white-180x180.gif',
        'La Puglia': 'https://www.lapugliasm.com/wp-content/uploads/la-puglia-logo.png',
        # santamonica.gov no longer serves a farmers-market logo (the old path
        # 404s and the site exposes no og:image/icon). Use the official market
        # header image from the city's Bynder CDN so the source has a picture.
        'Santa Monica Farmers Markets': 'https://cityofsantamonica.getbynder.com/m/3c685e9639708c15/Desktop_Header-Baskets-of-Multi-Colored-Cherry-Tomatoes.jpg',
        'Boulevard Music': 'https://www.boulevardmusic.com/wp-content/uploads/2016/08/BlvdLogoCrossroads.png',
        # Absent from SOURCE_URLS on purpose: the venue's Google Sites page has
        # no logo to scrape, so use the profile image from its DICE venue page.
        '2220 Arts + Archives': 'https://dice-media.imgix.net/attachments/2021-10-08/0b55581e-d264-4ed9-9eef-1176cb32d0f4.jpg?rect=0%2C0%2C1238%2C1238&w=256',
        'ICA LA': 'https://d1u1wt6xlk1ysg.cloudfront.net/assets/favicons/apple-touch-icon-5952eefeeb7f7ca52e7de79fa37b028093788b453de7b4fdf538d793d9a3ed61.png',
        'Armory Center for the Arts': 'https://armoryarts.org/resources/themes/armory/images/logo.svg',
        'Charlie James Gallery': 'https://images.squarespace-cdn.com/content/v1/5fa196c157852a3ac79f4c49/1614977966073-CBA11YWGZKJKOU4ZJG1B/CJG_logo.jpg',
        'ONE Archives at USC': 'https://one.usc.edu/themes/custom/onearchives_theme/favicon.svg',
        'LACE': 'https://welcometolace.org/wp-content/uploads/2020/03/LACE-Favicon-300x300.png',
        'Corey Helford Gallery': 'https://coreyhelfordgallery.com/favicon.png',
        'Giant Robot': 'https://www.giantrobot.com/cdn/shop/files/favicon-gr_f33bde9a-3490-4f3d-a794-931d0b3f1a32.png?width=192',
        'TAG Gallery': 'https://images.squarespace-cdn.com/content/v1/58c32a05bf629a853350a231/9577ac66-cb0f-45f0-8ffa-f2214202c993/favicon.ico?format=300w',
        'Shoshana Wayne Gallery': 'https://images.squarespace-cdn.com/content/v1/5639b696e4b010391610223a/1448245834418-F39US6FID1WSWEMEXW6I/favicon.ico',
        'DATALAND': 'https://dataland.art/assets/favicon-black.png',
        'Marciano Art Foundation': 'https://marcianoartfoundation.org/wp-content/themes/marciano/images/favicon.ico',
        'The Brick': 'https://images.squarespace-cdn.com/content/v1/5d0aa5dc75952b0001fc25fe/9a67d377-ab48-469a-bff6-7103c5f2e164/favicon.ico?format=300w',
        'Coaxial Arts': 'https://d1y725bggpogzt.cloudfront.net/eyJidWNrZXQiOiAid2l0aGZyaWVuZCIsICJrZXkiOiAibGVnYWN5L29yZ2FuaXphdGlvbnMvdGxuYWpzbmxicWljcnkyZi9yd2F4ZXguanBnIiwgImVkaXRzIjogeyJyZXNpemUiOiB7IndpZHRoIjogMzAwLCAiaGVpZ2h0IjogMzAwLCAiZml0IjogImNvdmVyIn19fQ==',
        'Fulcrum Arts': 'https://www.fulcrumarts.org/wp-content/themes/fulcrumarts/assets/favicon/favicon-192x192.png',
        'Musichead Gallery': 'https://musichead.com/cdn/shop/files/Musichead-Logo.png?width=192',
        'Vielmetter Los Angeles': 'https://vielmetter.com/wp-content/uploads/2023/08/cropped-favicon-3-1-192x192.png',
        'Night Gallery': 'https://s3.amazonaws.com/files.collageplatform.com.prod/image_cache/apple_touch_icon4/application/58efe75202a9377c212b12c6/910ece584828cd47ea3fafa578bf4b03.jpeg',
        'Francois Ghebaly': 'https://ghebaly.com/usr/images/preferences/untitled-3.ico',
        'Nicodim Gallery': 'https://s3.amazonaws.com/files.collageplatform.com.prod/image_cache/favicon/application/554a393b07a72c743f763dae/067125b842d8e398d13bc02dd7a489cc.png',
        'Luis De Jesus Los Angeles': 'https://s3.amazonaws.com/files.collageplatform.com.prod/image_cache/favicon/application/5d9cbba6a5aa2c5f038b4567/6afd573bb3437068d110e6ea974b3b3b.jpeg',
        'Wilding Cran Gallery': 'https://wildingcran.com/images/favicon.ico',
        'Bowers Museum': 'https://www.bowers.org/images/favicon.ico',
        'Clockshop': 'https://clockshop.org/wp-content/uploads/2024/09/cropped-clockshop_avatar_F-2-300x300.png',
        'Gallery Platform LA': 'https://www.galleryplatform.la/assets/icons/icon-192x192.png',
        'The Culver Steps': 'https://theculversteps.com/wp-content/uploads/2022/04/cropped-TheCulverSteps-Favicon-270x270.png',
    }

    def __init__(self, cache_dir: str = "static/logos"):
        """Initialize logo scraper with cache directory."""
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })

    def get_logo_url(self, source: str) -> Optional[str]:
        """
        Get logo URL for a given source.

        Args:
            source: Source name (e.g., 'Santa Monica', 'Timeout LA')

        Returns:
            URL to logo image or None if not found
        """
        # Check if source has mappings configured
        if source not in self.SOURCE_URLS and source not in self.FALLBACK_LOGOS:
            logger.warning(
                f"Source '{source}' is missing from both SOURCE_URLS and FALLBACK_LOGOS. "
                f"Add it to src/utils/logo_scraper.py for logo support. "
                f"Run 'python check_missing_logos.py' to see all missing sources."
            )
            return None

        # Try to scrape logo from the source website
        scraped_url = self._scrape_logo(source)
        if scraped_url:
            return scraped_url

        # Fall back to known logo URLs
        return self.FALLBACK_LOGOS.get(source)

    def _scrape_logo(self, source: str) -> Optional[str]:
        """
        Scrape logo from source website.

        Args:
            source: Source name

        Returns:
            URL to logo or None
        """
        base_url = self.SOURCE_URLS.get(source)
        if not base_url:
            logger.warning(f"No URL configured for source: {source}")
            return None

        try:
            response = self.session.get(base_url, timeout=10)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, 'html.parser')

            # Try multiple strategies to find the logo
            logo_url = (
                self._find_logo_in_header(soup, base_url) or
                self._find_logo_in_meta(soup, base_url) or
                self._find_logo_in_footer(soup, base_url)
            )

            return logo_url

        except Exception as e:
            logger.error(f"Error scraping logo for {source}: {e}")
            return None

    def _find_logo_in_header(self, soup: BeautifulSoup, base_url: str) -> Optional[str]:
        """Find logo in page header."""
        header = soup.find('header') or soup.find('div', class_='header')
        if not header:
            return None

        # Look for logo images
        logo_selectors = [
            ('img', {'class': 'logo'}),
            ('img', {'class': 'site-logo'}),
            ('img', {'id': 'logo'}),
            ('a', {'class': 'logo'}),
            ('a', {'class': 'site-logo'}),
        ]

        for tag, attrs in logo_selectors:
            elem = header.find(tag, attrs)
            if elem:
                if tag == 'img':
                    src = elem.get('src') or elem.get('data-src')
                    if src:
                        return self._normalize_url(src, base_url)
                elif tag == 'a':
                    img = elem.find('img')
                    if img:
                        src = img.get('src') or img.get('data-src')
                        if src:
                            return self._normalize_url(src, base_url)

        return None

    def _find_logo_in_meta(self, soup: BeautifulSoup, base_url: str) -> Optional[str]:
        """Find logo in meta tags."""
        # Check Open Graph image
        og_image = soup.find('meta', property='og:image')
        if og_image and og_image.get('content'):
            return self._normalize_url(og_image['content'], base_url)

        # Check Twitter image
        twitter_image = soup.find('meta', attrs={'name': 'twitter:image'})
        if twitter_image and twitter_image.get('content'):
            return self._normalize_url(twitter_image['content'], base_url)

        return None

    def _find_logo_in_footer(self, soup: BeautifulSoup, base_url: str) -> Optional[str]:
        """Find logo in page footer."""
        footer = soup.find('footer')
        if not footer:
            return None

        logo_img = footer.find('img', {'class': 'logo'}) or footer.find('img', {'class': 'site-logo'})
        if logo_img:
            src = logo_img.get('src') or logo_img.get('data-src')
            if src:
                return self._normalize_url(src, base_url)

        return None

    def _normalize_url(self, url: str, base_url: str) -> str:
        """Normalize relative URLs to absolute URLs."""
        if url.startswith('http://') or url.startswith('https://'):
            return url
        elif url.startswith('//'):
            return f'https:{url}'
        elif url.startswith('/'):
            return f'{base_url}{url}'
        else:
            return f'{base_url}/{url}'

    def download_logo(self, source: str) -> Optional[str]:
        """
        Download and cache logo locally.

        Args:
            source: Source name

        Returns:
            Local path to cached logo or None
        """
        # Check for manually provided logos with alternative naming patterns
        alternative_names = self._get_alternative_filenames(source)
        for alt_filename in alternative_names:
            alt_filepath = self.cache_dir / alt_filename
            if alt_filepath.exists():
                if not looks_like_image(alt_filepath.read_bytes()[:4096]):
                    logger.warning(f"Ignoring {alt_filename}: not an image")
                    continue
                logger.info(f"Using manually provided logo: {alt_filename}")
                return f"/static/logos/{alt_filename}"

        logo_url = self.get_logo_url(source)
        if not logo_url:
            logger.warning(
                f"No logo URL found for source '{source}'. "
                f"Check SOURCE_URLS and FALLBACK_LOGOS in src/utils/logo_scraper.py"
            )
            return None

        try:
            # Create filename from source name
            # Extract extension from URL, removing query parameters
            from urllib.parse import urlparse
            parsed_url = urlparse(logo_url)
            path = parsed_url.path
            ext = Path(path).suffix

            # Use appropriate extension or default to .png
            if not ext or ext not in ['.svg', '.png', '.jpg', '.jpeg', '.gif', '.webp']:
                ext = '.png'

            filename = f"{logo_basename(source)}{ext}"
            filepath = self.cache_dir / filename

            # Download if not already cached (or if the cached file is broken)
            if not filepath.exists() or not looks_like_image(filepath.read_bytes()[:4096]):
                response = self.session.get(logo_url, timeout=10)
                response.raise_for_status()
                if not looks_like_image(response.content):
                    logger.warning(
                        f"Logo URL for {source} did not return an image "
                        f"({response.headers.get('Content-Type')}, "
                        f"{len(response.content)} bytes): {logo_url}"
                    )
                    return None

                with open(filepath, 'wb') as f:
                    f.write(response.content)

                logger.info(f"Downloaded logo for {source} to {filepath}")

            # Return web-accessible path
            return f"/static/logos/{filename}"

        except Exception as e:
            logger.error(f"Error downloading logo for {source}: {e}")
            return None

    def _get_alternative_filenames(self, source: str) -> list:
        """
        Get alternative filename patterns for manually provided logos.

        Args:
            source: Source name

        Returns:
            List of possible alternative filenames
        """
        alternatives = []

        # Standard name with common extensions
        base_name = logo_basename(source)

        # Special case mappings for manually provided logos with shortened names
        manual_mappings = {
            "m.i.'s_westside_comedy_theater": "westside_comedy",
            "the_penmar": "penmar",
        }

        # Check multiple variations
        for ext in ['.png', '.jpg', '.jpeg', '.svg', '.gif', '.webp']:
            # Check manual mapping first (highest priority)
            if base_name in manual_mappings:
                # Prioritize _full version first
                alternatives.append(manual_mappings[base_name] + '_full' + ext)
                alternatives.append(manual_mappings[base_name] + ext)

            # With "the_" prefix removed
            alternatives.append(base_name.replace('the_', '') + ext)
            # Original name
            alternatives.append(base_name + ext)
            # Without quotes/apostrophes
            alternatives.append(base_name.replace("'", '').replace('"', '') + ext)

        return alternatives

    def get_all_logos(self) -> Dict[str, str]:
        """
        Get all source logos.

        Returns:
            Dictionary mapping source names to logo URLs
        """
        logos = {}
        for source in self.SOURCE_URLS.keys():
            logo_url = self.get_logo_url(source)
            if logo_url:
                logos[source] = logo_url
        return logos


def get_logo_for_source(source: str) -> Optional[str]:
    """
    Convenience function to get logo URL for a source.

    Args:
        source: Source name

    Returns:
        Logo URL or None
    """
    scraper = LogoScraper()
    return scraper.get_logo_url(source)
