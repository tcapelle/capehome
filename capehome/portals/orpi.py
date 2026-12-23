"""Orpi"""
import html
import re

from ..parse import first, to_int
from .base import fill, soup_text, uniq


def orpi(web, known, town, **opts):
    base = "https://www.orpi.com"
    t = web.get(f"{base}/annonces-immobilieres-{town['slug']}/vente-maison/")
    for href in uniq(re.findall(r'href="(/annonce-vente-maison-[^"?]+)', t)):
        if f"-{town['slug']}-{town['postcode']}-" not in href:
            continue
        p = web.get(base + href)
        x = soup_text(p)
        d = dict(source_id=first(town["postcode"] + r"-(.+?)/?$", href), url=base + href, city=town["name"], agency="Orpi",
                 title=x[:100], price=to_int(first(r"([\d\s\u00a0\u202f]{6,})\s*€", x)),
                 surface=to_int(first(r"(\d+)(?:,\d+)?\s*m", x)), rooms=to_int(first(r"(\d+) pièces", x)),
                 description=x[:4000], photos=uniq(html.unescape(u) for u in re.findall(r'https://[^"\s]*cloudimg\.io/[^"\s]+', p)))
        yield fill(d, x)
