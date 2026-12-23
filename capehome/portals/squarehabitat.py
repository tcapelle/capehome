"""Square Habitat"""
import json
import re

from ..parse import first, to_int
from .base import between, fill, uniq


def squarehabitat(web, known, town, **opts):
    base = "https://www.squarehabitat.fr"
    t = web.get(f"{base}/annonces/achat/bien/maison/immobilier/{town['region']}/{town['department']['slug']}/{town['slug']}-{town['postcode']}")
    for href in uniq(re.findall(rf'href="(/[^"]+/achat-ancien/maison/{town["slug"]}/[0-9a-f-]{{36}})"', t)):
        # the price lives on the detail page, and there are only a handful of ads
        p = web.get(base + href)
        field = lambda k: first(rf'"{k}":"?([^",}}]+)', p)
        desc = first(r'"texteAnnonce":"((?:[^"\\]|\\.)*)"', p)
        desc = re.sub(r"<[^>]+>", " ", json.loads(f'"{desc}"')) if desc else ""
        ids = uniq(re.findall(r'"type":"Photo"[^}]*?"externalId":"([0-9a-f-]{36})"', between(p, '"medias":[', "]")))  # the first list; later ones are other houses
        d = dict(source_id=href.rsplit("/", 1)[1], url=base + href, city=town["name"], agency="Square Habitat",
                 title=f"Maison {field('nbPieces')} pièces {field('surfaceHabitable')} m²", description=desc,
                 price=to_int(field("prixVente")), surface=to_int(field("surfaceHabitable")), rooms=to_int(field("nbPieces")),
                 bedrooms=to_int(field("nbChambres")), dpe=field("dpeLettre"), year=to_int(field("anneeConstruction")),
                 photos=[f"{base}/medias/biens/m/{i}.webp" for i in ids])
        d["conso"], d["ges"], d["dpe_date"] = to_int(field("dpeConsommation")), to_int(field("dpeEmission")), (field("dpeDate") or "")[:10] or None
        if field("latitude"):
            m = re.search(r'"localisationInfos":\{"longitude":([\d.]+),"latitude":([\d.]+)', p)
            if m:
                d["lat"], d["lng"], d["geo"] = float(m[2]), float(m[1]), "area"
        yield fill(d, desc)
