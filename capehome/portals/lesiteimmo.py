"""LeSiteImmo (aggregates many agencies)"""
import json
import re

from ..parse import to_int
from .base import fill


def nuxt(page):
    m = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    arr = json.loads(m.group(1))

    def get(i, depth=0):
        if not isinstance(i, int) or i < 0 or depth > 7:
            return None
        v = arr[i]
        if isinstance(v, dict):
            return {k: get(x, depth + 1) for k, x in v.items()}
        if isinstance(v, list):
            if v and isinstance(v[0], str):
                return get(v[1], depth + 1) if len(v) > 1 and isinstance(v[1], int) else None
            return [get(x, depth + 1) for x in v]
        return v

    for i, v in enumerate(arr):
        if isinstance(v, dict) and "price_history" in v and "gedeon_id" in v:
            keep = ("title", "description", "price", "rooms", "bedrooms", "surface", "extras",
                    "created_at", "address", "agency", "photos", "type", "price_history")
            return {k: get(v[k]) for k in keep if k in v}
    raise ValueError("LeSiteImmo payload changed")


def lesiteimmo(web, known, town, **opts):
    here = f"{town['slug']}-{town['postcode']}"
    base, seen = f"https://www.lesiteimmo.com/acheter/maison/{here}", set()
    for page in range(1, 8):
        t = web.get(base + (f"?page={page}" if page > 1 else ""))
        ads = []
        for s in re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", t, re.S):
            j = json.loads(s)
            if isinstance(j, dict) and j.get("mainEntity"):
                ads = [x["item"] for x in j["mainEntity"]["itemListElement"]]
        fresh = [a for a in ads if a["url"] not in seen and f"/{here}/" in a["url"]]
        if not fresh:
            break
        for a in fresh:
            seen.add(a["url"])
            pid = a["url"].rsplit("/", 1)[1]
            it = a["offers"]["itemOffered"]
            d = dict(source_id=pid, url=a["url"], city=town["name"], title=a.get("name") or it.get("name") or "Maison", price=to_int(a["offers"]["price"]),
                     surface=to_int((it.get("floorSize") or {}).get("value")), rooms=it.get("numberOfRooms"),
                     bedrooms=it.get("numberOfBedrooms"), agency=(a["offers"].get("seller") or {}).get("name"),
                     posted=a.get("datePosted"))
            if pid not in known:
                n = nuxt(web.get(a["url"]))
                ex = n.get("extras") or {}
                d["description"] = (n.get("description") or {}).get("fr") or a.get("description")
                d["photos"] = [p["url"] for p in n.get("photos") or []]
                d["dpe"] = ex.get("dpe_conso_en_lettre")
                d["conso"], d["ges"], d["dpe_date"] = ex.get("dpe_conso_en"), ex.get("dpe_ges"), ex.get("dpe_date")
                d["district"] = ex.get("quartier")
                d["land"] = to_int(ex.get("surface_terrain"))
                d["year"] = to_int(ex.get("annee_construction"))
                d["has_garden"] = bool(ex.get("jardin"))
                c = ((n.get("address") or {}).get("coordinates") or {}).get("coordinates")
                if c and (n.get("address") or {}).get("line1"):  # without a street it is a default pin
                    d["lng"], d["lat"], d["geo"] = c[0], c[1], "area"
                fill(d, f"{d['title']}. {d['description']}")
            yield d
        if len(ads) < 20:
            break
