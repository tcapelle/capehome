"""Finds where a house really is.

Every house for sale needs an energy certificate, and ADEME publishes them with their address. An ad's exact
consumption, emissions, date and floor area usually single out one certificate. The town in the ad is never trusted.
"""
import time
from datetime import date, timedelta

import requests

from .sources import UA

API = "https://data.ademe.fr/data-fair/api/v1/datasets/dpe03existant/lines"
FIELDS = "numero_dpe,adresse_ban,nom_commune_ban,adresse_brut,nom_commune_brut,code_postal_brut,surface_habitable_logement,conso_5_usages_par_m2_ep,emission_ges_5_usages_par_m2,date_etablissement_dpe,annee_construction,_geopoint"


def get(url, **params):
    time.sleep(.4)
    r = requests.get(url, params=params, headers={"User-Agent": UA}, timeout=40)
    r.raise_for_status()
    return r.json()


def query(qs, near=None):
    extra = {"geo_distance": f"{near[1]},{near[0]},20000"} if near else {}
    return get(API, size=200, select=FIELDS, qs=qs, **extra)["results"]


def error(c, surface, conso, ges):
    """0 is a perfect match. Register figures may carry a decimal the ad dropped."""
    return (abs(c["surface_habitable_logement"] - surface) / 1.5 + abs(c["conso_5_usages_par_m2_ep"] - conso) / 1.5
            + abs(c["emission_ges_5_usages_par_m2"] - ges))


def address(c):
    raw = (c.get("adresse_brut") or "").strip()
    if c.get("adresse_ban") and raw[:1].isdigit() and not c["adresse_ban"][0].isdigit() and "\n" not in raw:
        return f"{raw}, {c.get('nom_commune_ban')}"  # keep the house number the geocoder lost
    return (c.get("adresse_ban") or f"{c.get('adresse_brut')}, {c.get('nom_commune_brut')}").replace("\n", ", ")


def choose(rows, surface, conso, ges, dated, year=None):
    """-> (certificate, 'address' | 'probable') or (None, reason)"""
    rows = [r for r in rows if None not in (r.get("surface_habitable_logement"), r.get("conso_5_usages_par_m2_ep"), r.get("emission_ges_5_usages_par_m2"))]
    if dated:  # the date does the work, so the floor area may be loose (ads often count extra rooms)
        rows = [r for r in rows if abs(r["conso_5_usages_par_m2_ep"] - conso) <= max(2, .015 * conso)
                and abs(r["emission_ges_5_usages_par_m2"] - ges) <= 1 and abs(r["surface_habitable_logement"] - surface) <= .12 * surface]
        if len({address(r) for r in rows}) == 1:
            return rows[0], "address"
        return None, f"{len(rows)} certificates fit" if rows else "no certificate fits"
    best = {}
    for r in rows:
        e = error(r, surface, conso, ges)
        best[address(r)] = min(best.get(address(r), (99, None)), (e, r), key=lambda x: x[0])
    ranked = sorted(best.values(), key=lambda x: x[0])
    if ranked and ranked[0][0] <= 2 and (len(ranked) == 1 or ranked[1][0] - ranked[0][0] >= 1):
        built = ranked[0][1].get("annee_construction")
        if year and built and abs(built - year) > 15:
            return None, f"closest certificate is for a house built in {built}"
        return ranked[0][1], "address" if year and built and abs(built - year) <= 1 else "probable"
    return None, "could be: " + "; ".join(address(r) for e, r in ranked[:3] if e <= 3) if ranked and ranked[0][0] <= 3 else "no certificate fits"


def find(surface, conso, ges, day, centre, department, year=None):
    box = f"conso_5_usages_par_m2_ep:[{conso * .98 - 1:.1f} TO {conso * 1.02 + 1:.1f}] AND emission_ges_5_usages_par_m2:[{ges - 1} TO {ges + 1}]"
    if day:
        d = date.fromisoformat(day)
        a, b = d - timedelta(days=4), d + timedelta(days=7)
        dates = f"(date_etablissement_dpe:[{a} TO {b}] OR date_visite_diagnostiqueur:[{a} TO {b}])"
        hit, how = choose(query(f"{dates} AND {box}", centre), surface, conso, ges, True)
        if hit:
            return hit, how
        # some certificates were never geocoded, so a search around the town misses them
        rows = [r for r in query(f"{dates} AND {box} AND surface_habitable_logement:[{surface - 2} TO {surface + 2}]")
                if not r.get("_geopoint") and str(r.get("code_postal_brut") or "").startswith(department)]
        hit, how = choose(rows, surface, conso, ges, True)
        if hit:
            return hit, how
        return None, "no certificate with that date yet (the register can lag a few weeks)"  # a dated ad must match its date
    return choose(query(f"{box} AND surface_habitable_logement:[{surface - 3} TO {surface + 3}]", centre), surface, conso, ges, False, year)


def commune(lat, lng):
    r = get("https://geo.api.gouv.fr/communes", lat=lat, lon=lng, fields="nom")
    return r[0]["nom"] if r else None


def geocode(text):
    f = get("https://data.geopf.fr/geocodage/search", q=text.replace("\n", " "), limit=1).get("features")
    return (f[0]["geometry"]["coordinates"][1], f[0]["geometry"]["coordinates"][0]) if f else (None, None)


def locate_house(h, centre, department):
    """h needs surface, conso, ges, dpe_date and, for private ads, the seller's own lat/lng."""
    out = dict(status="none", address=None, town=None, lat=None, lng=None, note=None)
    if h.get("conso") and h.get("ges") is not None and h.get("surface"):
        hit, how = find(h["surface"], h["conso"], h["ges"], h.get("dpe_date"), centre, department, h.get("year"))
        if hit:
            if hit.get("_geopoint"):
                lat, lng = map(float, hit["_geopoint"].split(","))
            else:
                lat, lng = geocode(address(hit))
            town = (commune(lat, lng) if lat else None) or hit.get("nom_commune_ban") or (hit.get("nom_commune_brut") or "").title()
            return dict(status=how, address=address(hit), town=town, lat=lat, lng=lng, note=f"energy certificate {hit['numero_dpe']}")
        out["note"] = how
    else:
        out["note"] = "the ad gives no exact energy figures"
    if h.get("geo") == "street" and h.get("lat"):
        return dict(status="seller", address=None, town=commune(h["lat"], h["lng"]), lat=h["lat"], lng=h["lng"], note="street entered by the seller")
    return out
