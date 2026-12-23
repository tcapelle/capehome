"""Barnes"""
import re

from ..parse import first, norm, to_int
from .base import between, fill, soup_text, uniq


def barnes(web, known, town, **opts):
    base = "https://www.barnes-montblanc.com"
    here = f"/achat-immobilier-luxe/{town['slug']}-{town['postcode']}"
    t = web.get(base + here)
    for href in uniq(h.split("?")[0] for h in re.findall(rf'href="({here}/[^"]+)"', t)):
        if not re.search(r"^(?:maison|villa|chalet|propriete|hotel).*-\d+$", href.rsplit("/", 1)[1]):
            continue
        p = web.get(base + href)
        x = soup_text(p)
        main = x[:x.find("Type de bien :") + 400] if "Type de bien :" in x else x
        title = (first(r"BARNES (?:Aix-les-Bains|[A-ZÀ-Ý][\w-]+)\s*[-–|:]?\s*(.{10,140}?)\s+(?:Voir|Plus|En savoir|Situ|Contact)", x.split("CES BIENS")[0]) or "Maison Barnes").strip()
        # Barnes files the whole region under one town: believe only the title
        d = dict(source_id=href.rsplit("-", 1)[1], url=base + href, city=town["name"] if norm(town["name"]) in norm(title) else "ailleurs", agency="Barnes",
                 title=title,
                 price=to_int(first(r"([\d\s\u00a0\u202f]{6,})\s*€", main)), surface=to_int(first(r"(\d+)\s*m²", x)),
                 bedrooms=to_int(first(r"chambres?\s*:?\s*(\d+)", main)), description=between(main, "informations ", "Les informations sur les risques", "Voir nos honoraires")[:4000],
                 photos=uniq(re.findall(r'https://www\.barnes-montblanc\.com/uploads/accommodations/\d+/pictures/\d+/show\.jpg', p)))
        yield fill(d, main)
