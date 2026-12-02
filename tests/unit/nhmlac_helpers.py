"""Builders for the NHMLAC day-grouped calendar HTML, shared by the NHM and
La Brea Tar Pits scraper tests. Markup mirrors the live pages, including the
<h3><p>Title</p></h3> nesting that HTML parsers split apart."""


def card(title, tag='nhm', labels=('Tours & Activities', 'Kids & Family'), freq='', through='',
         times=('11:00 am',), notes='', href='/calendar/some-program'):
    label_html = ''.join(f'<span class="bc-u-callout-label">{label} </span>' for label in labels)
    freq_html = f'<span class="bc-f-cal-freq">{freq}</span>' if freq else ''
    through_html = f'<span class="bc-f-cal-sub-title">through\n   {through}</span>' if through else ''
    time_html = ''.join(f'<li>{t}</li>' for t in times)
    return (
        '<div class="bc-c-callout-sm-horz bc-c-callout-sm-horz--calendar">'
        f'<a class="bc-c-callout-sm-horz__block-link" href="{href}"><div class="bc-l-grid">'
        '<div class="media"><img src="/sites/default/files/pic.jpg" alt=""></div>'
        '<div class="bc-c-callout-sm-horz__content">'
        f'<div class="bc-u-tag">\n  {tag}\n</div>'
        f'<div class="bc-f-label-sm">{label_html}</div>'
        f'<h3 class="bc-f-teaser-title bc-u-mg-btm--xs">  <p>{title}</p>\n</h3>'
        '<div class="bc-u-mg-btm--s"><p>About the program.</p></div></div>'
        f'<div class="bc-c-callout-sm-horz__date"><h4 class="bc-f-teaser-title">{freq_html}{through_html}</h4>'
        f'<div class="bc-time-lower--container"><ul>{time_html}</ul>'
        f'<div class="bc-f-special-notes-description"><p>{notes}</p></div></div></div>'
        '</div></a></div>'
    )


def day_block(day, *cards):
    return (
        '<div class="events-main-list-day">'
        f'<h2 class="bc-f-month-heading">{day:%B %Y}</h2>'
        '<div class="events-main-list-day__date">'
        f'<h3 class="bc-f-h5">{day:%A}</h3><div data-month="{day:%B}" class="bc-f-h6">{day:%B}</div>'
        f'<div class="bc-f-display">{day:%d}</div></div>'
        + ''.join(cards) + '</div>'
    )


def page(*blocks):
    return '<html><body><div id="events-listing">' + ''.join(blocks) + '</div></body></html>'


def through_text(day):
    """The calendar's 'MM/DD/YY' bound."""
    return f"{day:%m/%d/%y}"
