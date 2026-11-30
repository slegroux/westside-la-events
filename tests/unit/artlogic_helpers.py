"""
Shared builders for the Artlogic gallery scraper tests.

The markup mirrors a live Artlogic /exhibitions/ page, trimmed to the parts the
parser reads. Dates are generated relative to today in the same "12 Sep 2026"
form the sites print.
"""
from datetime import datetime, timedelta


def day(offset):
    return (datetime.now() + timedelta(days=offset)).date()


def span(start_offset, end_offset):
    """('12 Sep 2026 - 9 Jan 2027', start_date, end_date) for offsets from today."""
    start, end = day(start_offset), day(end_offset)
    text = f'{start.day} {start:%b %Y} - {end.day} {end:%b %Y}'
    return text, start, end


def item(title, date_text, href='', subtitle='', location='', blurb='', image_id=None):
    link_open, link_close = (f'<a href="{href}">', '</a>') if href else ('', '')
    img = ''
    if image_id:
        src = f'https://static-assets.artlogic.net/w_750/ws-x/usr/images/exhibitions/main_image_override/{image_id}/p.jpg'
        img = (f'<span class="image"><img alt="x" src="data:image/gif;base64,R0lG" '
               f'data-responsive-src="{{\'750\': \'{src}\', \'345\': \'{src}\'}}"/></span>')
    return (
        f'<li>{link_open}{img}<div class="content"><h2>{title}</h2>'
        + (f'<span class="subtitle">{subtitle}</span>' if subtitle else '')
        + f'<span class="date">{date_text}</span>'
        + (f'<span class="location">{location}</span>' if location else '')
        + f'<span class="description prose">{blurb}</span></div>{link_close}</li>'
    )


def grid(kind, *items):
    return (f'<div id="exhibitions-grid-{kind}"><div class="subheading"><span>{kind}</span></div>'
            f'<div class="records_list"><ul>{"".join(items)}</ul></div></div>')


def listing(*grids):
    return f'<html><body><div id="exhibitions-grid-container">{"".join(grids)}</div></body></html>'


def detail(text):
    return f'<html><head><title>x</title></head><body><nav>menu</nav><div class="content"><p>{text}</p></div></body></html>'


def run(scraper, pages):
    """Serve pages[url] from fetch_page; return (events, urls fetched in order)."""
    fetched = []

    def fetch_page(url, retry=3):
        fetched.append(url)
        return pages.get(url)

    scraper.fetch_page = fetch_page
    return scraper.scrape(), fetched
