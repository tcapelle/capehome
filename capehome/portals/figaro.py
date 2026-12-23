"""Figaro Immobilier (aggregator, includes networks that refuse scripts, e.g. Capifrance)"""
import json
import re

from ..parse import slug, to_int
from .base import fill


def payload(page):
    """Decode a Nuxt 3 page payload: one flat array where objects point to other entries by index."""
    m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        raise ValueError("no Nuxt payload: the page layout changed or the site refused the request")
    arr = json.loads(m.group(1))

    def get(i, depth=0):
        if not isinstance(i, int) or not 0 <= i < len(arr) or depth > 14:
            return None
        v = arr[i]
        if isinstance(v, dict):
            return {k: get(x, depth + 1) for k, x in v.items()}
        if isinstance(v, list):
            if v and isinstance(v[0], str) and v[0] in ("Reactive", "ShallowReactive", "Ref", "ShallowRef", "EmptyRef", "Date", "Set", "NuxtError"):
                return get(v[1], depth + 1) if len(v) > 1 else None
            return [get(x, depth + 1) for x in v]
        return v
    return arr, get


def figaro(web, known, town, path=None, **opts):
    path = path or f"immobilier-vente-maison-{town['slug']}+{town['postcode']}"
    seen = set()
    for page in range(1, 6):
        arr, get = payload(web.get(f"https://immobilier.lefigaro.fr/annonces/{path}.html" + (f"?page={page}" if page > 1 else "")))
        ads = [get(i) for i, v in enumerate(arr) if isinstance(v, dict) and "transmitter" in v and "price" in v and "area" in v]
        fresh = [a for a in ads if a["id"] not in seen]
        if not fresh:
            break
        for a in fresh:
            seen.add(a["id"])
            loc = a.get("location") or {}
            city = re.sub(r"\s*\(.*\)$", "", loc.get("city") or town["name"])
            if slug(city) not in town["communes"]:
                continue
            dpe = a.get("dpe") or {}
            client = a.get("client") or {}
            d = dict(source_id=a["id"], url=a.get("recordLink") or f"https://immobilier.lefigaro.fr/annonces/annonce-{a['id']}.html",
                     title=a.get("title") or f"Maison {a.get('roomCountLabel') or ''} {a.get('area') or ''} m²".strip(),
                     description=a.get("description") or a.get("descriptionSeo"), price=to_int(a.get("price")), surface=to_int(a.get("area")),
                     land=to_int(a.get("areaGround")), rooms=to_int(a.get("roomCount")), bedrooms=a.get("bedRoomCount"), city=city,
                     agency=client.get("brandName") or client.get("name"), conso=to_int(dpe.get("energy")) or None, ges=to_int(dpe.get("ges")) if dpe.get("energy") else None,
                     dpe=dpe.get("energyCategory") if dpe.get("energyCategory") in tuple("ABCDEFG") else None, district=loc.get("district"), posted=(a.get("firstPublicationDate") or "")[:10] or None,
                     photos=[(p.get("url") or {}).get("medium") for p in (a.get("images") or {}).get("photos") or [] if p.get("url")])
            if loc.get("latitude") and not loc.get("isAiDistrict"):
                d.update(lat=loc["latitude"], lng=loc["longitude"], geo="area")
            yield fill(d, d["description"] or "")
        if len(ads) < 20:
            break
