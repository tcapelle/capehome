"""Laforêt"""
import re

from bs4 import BeautifulSoup

from ..parse import first, to_int
from .base import between, fill, soup_text, uniq


def laforet(web, known, town, **opts):
    t = web.get(f"https://www.laforet.com/ville/achat-maison-{town['slug']}-{town['postcode']}")
    s = BeautifulSoup(t, "lxml")
    for a in s.select(f'a[href*="/acheter/{town["slug"]}/maison-"]'):
        url = a["href"].split("#")[0]
        if not a.h3:
            continue
        card = re.sub(r"\s+", " ", a.get_text(" "))
        pid = url.rsplit("-", 1)[1]
        d = dict(source_id=pid, url=url, city=town["name"], agency="Laforêt", title="Maison " + between(card, f"({town['postcode']})", "Cheminée", "Surf.")[:60],
                 price=to_int(first(r"([\d\s\u00a0\u202f]{6,})€", card)), surface=to_int(first(r"(\d+) m²", card)),
                 rooms=to_int(first(r"(\d+) pièce", card)), bedrooms=to_int(first(r"(\d+) chambre", card)),
                 land=to_int(first(r"terrain\s*:\s*([\d\s\u00a0\u202f]+)", card)))
        if pid not in known:
            p = web.get(url)
            x = soup_text(p)
            d["description"] = between(x, " Description ", "Honoraires à la charge", "Mentions légales")
            d["year"] = to_int(first(r"Ann\. const\. : (\d{4})", x))
            d["photos"] = uniq(re.findall(r'https://laforetbusiness[^"\s&]+?\.jpg', p))
            m = re.search(r'lat&quot;:([\d.]+),&quot;lng&quot;:([\d.]+)', p)
            if m:
                d["lat"], d["lng"], d["geo"] = float(m[1]), float(m[2]), "area"
            fill(d, d["description"])
        yield d
