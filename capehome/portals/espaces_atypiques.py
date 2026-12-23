"""Espaces Atypiques"""
import re

from ..parse import first, to_int
from .base import between, energy, fill, soup_text, uniq


def espaces_atypiques(web, known, town, **opts):
    seen, here = set(), f"{town['postcode']}-{town['slug']}-"
    for page in range(1, 6):
        t = web.get(f"https://www.espaces-atypiques.com/{town['department']['slug']}/" + (f"page/{page}/" if page > 1 else ""))
        links = uniq(re.findall(r'https://www\.espaces-atypiques\.com/ventes/\d{5}-[^"/]+/', t))
        if not set(links) - seen:
            break
        for url in links:
            if url in seen:
                continue
            seen.add(url)
            name = url.rstrip("/").rsplit("/", 1)[1]
            if not name.startswith(here) or re.search(r"appartement|loft|duplex|etage|plateau|local", name):
                continue
            p = web.get(url)
            x = soup_text(p)
            m = re.search(r'"latitude":([\d.]+),"longitude":([\d.]+)', p)
            d = dict(source_id=name.rsplit("-", 1)[1], url=url, city=town["name"], agency="Espaces Atypiques",
                     title=name[len(here):].rsplit("-", 1)[0].replace("-", " ").capitalize(),
                     price=to_int(first(r"Prix de vente ([\d\s\u00a0\u202f]+)€", x)), surface=to_int(first(r"Surface (\d+) m", x)),
                     rooms=to_int(first(r"(\d+) pièces", x)), bedrooms=to_int(first(r"Chambres (\d+)", x)),
                     land=to_int(first(r"Terrain (\d+) m", x)), description=between(x, "€ ", "RÉF."),
                     photos=uniq(re.findall(r'https://www\.espaces-atypiques\.com/wp-content/uploads/\d+/[^"\s]+?\.jpg', p)))
            if m:
                d["lat"], d["lng"], d["geo"] = float(m[1]), float(m[2]), "area"
            energy(d, between(x, "Consommation énergie primaire", "Dont émissions"))
            yield fill(d, x)
