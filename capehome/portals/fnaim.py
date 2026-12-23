"""FNAIM"""
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..parse import first, to_int
from .base import between, energy, fill, soup_text, uniq


def fnaim(web, known, town, **opts):
    base = "https://www.fnaim.fr"
    s = BeautifulSoup(web.get(f"{base}/liste-annonces-immobilieres/17-acheter-maison-{town['slug']}-{town['postcode']}.htm"), "lxml")
    for li in s.select("ul.liste > li.item"):
        a = li.select_one("h3 a.linkAnnonce")
        if not a or a.get("data-code") != town["insee"]:
            continue
        title = a.get_text(strip=True)
        pid = a["data-id"]
        d = dict(source_id=pid, url=urljoin(base, a["href"]), city=town["name"], title=title, agency="FNAIM",
                 price=to_int(li.select_one("p.price").get_text() if li.select_one("p.price") else None),
                 surface=to_int(first(r"(\d+)\s*m²", title)), rooms=to_int(first(r"(\d+) pièce", title)),
                 bedrooms=to_int(first(r"(\d+) chambre", li.get_text(" "))), has_garden=bool(li.select_one(".typeJardin")))
        if pid not in known:
            p = web.get(d["url"])
            x = soup_text(p)
            d["description"] = between(x, "Description du bien", "Caractéristiques du bien", "Etat des risques")
            carac = between(x, "Caractéristiques du bien", "Localisation du bien")
            d["photos"] = uniq(re.findall(r'https://imagesv2\.fnaim\.fr/images\d/img/[0-9a-f]+\.jpg', p))
            energy(d, between(x, "Consommation énergétique", "Plus d'info"))
            fill(d, carac + " " + d["description"])
        yield d
