"""Bien'ici (aggregator: most agencies and networks publish here)"""
import html
import json
import re

import requests

from ..parse import slug, to_int
from .base import fill


def bienici(web, known, town, zone=None, **opts):
    """Its search feed gives everything, energy figures and a near-exact position included, so no detail page is read."""
    if not zone:
        raise ValueError(f"set portal_options: bienici: zone in towns/{town['key']}/town.yaml (see README)")
    start = 0
    while True:
        f = {"size": 100, "from": start, "filterType": "buy", "propertyType": ["house"], "zoneIdsByTypes": {"zoneIds": [zone]}, "onTheMarket": [True]}
        r = json.loads(web.get("https://www.bienici.com/realEstateAds.json?filters=" + requests.utils.quote(json.dumps(f, separators=(",", ":")))))
        for a in r["realEstateAds"]:
            if a.get("newProperty") or slug(a.get("city")) not in town["communes"]:
                continue  # new-builds are plans, not houses
            blur = a.get("blurInfo") or {}
            pos = blur.get("position") or {}
            d = dict(source_id=a["id"], url=f"https://www.bienici.com/annonce/vente/{slug(a.get('city'))}/maison/" + (f"{a['roomsQuantity']}pieces/" if a.get("roomsQuantity") else "") + a["id"],
                     title=a.get("title") or "Maison", description=html.unescape(re.sub(r"<br\s*/?>", "\n", a.get("description") or "")),
                     price=a.get("price"), surface=to_int(a.get("surfaceArea")), land=to_int(a.get("landSurfaceArea")), rooms=a.get("roomsQuantity"),
                     bedrooms=a.get("bedroomsQuantity"), year=a.get("yearOfConstruction"), city=a.get("city"), agency=a.get("accountDisplayName") or ("Mandataire indépendant" if a.get("accountType") == "mandatary" else None),
                     private=a.get("accountType") == "particulier", has_garden=a.get("hasGarden"),
                     conso=to_int(a.get("energyValue")), ges=to_int(a.get("greenhouseGazValue")), dpe=a.get("energyClassification") if a.get("energyClassification") in tuple("ABCDEFG") else None,
                     dpe_date=a.get("energyPerformanceDiagnosticDate"), district=(a.get("district") or {}).get("libelle"),
                     posted=None if (a.get("publicationDate") or "").startswith("1970") else (a.get("publicationDate") or "")[:10] or None,
                     condition="travaux à prévoir" if a.get("workToDo") else None,
                     photos=[p.get("url_photo") or p.get("url") for p in a.get("photos") or []])
            if pos.get("lat") and blur.get("radius", 999) <= 100:  # a 50 m disk is the street; bigger ones are only the area
                d.update(lat=pos["lat"], lng=pos["lon"], geo="area")
            yield fill(d, f"{d['title']}. {d['description']}") if d["description"] else d
        start += 100
        if start >= r.get("total", 0):
            break
