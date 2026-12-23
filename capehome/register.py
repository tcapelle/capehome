"""Finds where a house really is.

Every house for sale needs an energy certificate, and ADEME publishes them with their address. An ad's exact
consumption, emissions, date and floor area usually single out one certificate. The town in the ad is never trusted.

When those figures leave a doubt, other clues settle it: the size of the plot (land registry), the approximate pin of the
ad, the construction year and a street named in the text. One clue makes a certificate probable, two confirm it.
"""
import math
import re
import time
from datetime import date, timedelta

import requests

from .parse import dpe_letter, norm
from .sources import UA

VERSION = 1  # raise it to make the next refresh look again for every house not settled yet
API = "https://data.ademe.fr/data-fair/api/v1/datasets/dpe03existant/lines"
FIELDS = "numero_dpe,adresse_ban,nom_commune_ban,adresse_brut,nom_commune_brut,code_postal_brut,surface_habitable_logement,conso_5_usages_par_m2_ep,emission_ges_5_usages_par_m2,date_etablissement_dpe,annee_construction,_geopoint"


def get(url, **params):
    time.sleep(.4)
    r = requests.get(url, params=params, headers={"User-Agent": UA}, timeout=40)
    r.raise_for_status()
    return r.json()


LAND = "https://data.geopf.fr/wfs/ows"


def query(qs, near=None):
    extra = {"geo_distance": f"{near[1]},{near[0]},20000"} if near else {}
    return get(API, size=200, select=FIELDS, qs=qs, **extra)["results"]


def error(c, surface, conso, ges):
    """0 is a perfect match. Register figures may carry a decimal the ad rounded or cut off."""
    off = lambda real, said: 0 if int(real) == said else abs(real - said)
    return (off(c["surface_habitable_logement"], surface) / max(1.5, .01 * surface) + off(c["conso_5_usages_par_m2_ep"], conso) / 1.5
            + off(c["emission_ges_5_usages_par_m2"], ges))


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


def point(c):
    return tuple(map(float, c["_geopoint"].split(","))) if c.get("_geopoint") else None


def metres(a, b):
    return math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * math.cos(math.radians(a[0])))


def plots(where):
    """Land registry plots -> [((lat, lng), m²)]"""
    out = []
    for f in get(LAND, service="WFS", version="2.0.0", request="GetFeature", typeNames="CADASTRALPARCELS.PARCELLAIRE_EXPRESS:parcelle",
                 outputFormat="application/json", CQL_FILTER=where, count=500)["features"]:
        ring = [q for poly in f["geometry"]["coordinates"] for q in poly[0]]
        out.append(((sum(q[1] for q in ring) / len(ring), sum(q[0] for q in ring) / len(ring)), f["properties"]["contenance"]))
    return out


def on_plot(p, plot):
    """The address point sits at the door or on the street, so allow for the size of the plot."""
    return metres(p, plot[0]) <= 25 + .7 * math.sqrt(plot[1])


STREET = re.compile(r"\b(?:rue|avenue|av|boulevard|bd|chemin|allee|impasse|route|faubourg|place|quai|montee|square|clos)\b(?: (?:de|du|des|la|le|les|l'|d'))* ?[a-z0-9'-]+(?: [a-z0-9'-]+){0,4}")
AROUND = re.compile(r"(?:proche|proximite|pres|minutes?|mn|min|acces|metres|vers|entre|cote|donnant|vue)\b[^.!?;:\n]{0,40}$")


OFFICE = re.compile(r"\b(?:contact(?:ez)?|honoraires|office notarial|notaires?|etude|siege|agence situee|rsac|siret|tel|telephone)\b")


def streets(text):
    """Streets the ad says the house is in. 'Close to the avenue ...' does not count, nor does the seller's office."""
    t = OFFICE.split(norm(text))[0]
    return [m.group(0) for m in STREET.finditer(t) if not AROUND.search(t[:m.start()])]


def same_street(address, named):
    plain = lambda x: re.sub(r"[-']", " ", norm(x))
    own = re.sub(r"^\d+ ?(?:bis|ter|[a-d]\b)? ?", "", plain(re.sub(r"\b\d{5}\b.*|,.*", "", address))).strip()
    return bool(own) and any(re.match(re.escape(own) + r"\b(?! (?:de|du|des|d)\b)", plain(n)) for n in named)


def clues(c, h):
    """What else in the ad agrees with this certificate."""
    found, p, built = [], point(c), c.get("annee_construction")
    if h.get("year") and built and abs(built - h["year"]) <= 1:
        found.append("construction year")
    if p and h.get("geo") == "area" and h.get("lat") and metres(p, (h["lat"], h["lng"])) <= 300:
        found.append("position in the ad")
    if same_street(address(c), h.get("streets") or []):
        found.append("street in the ad")
    if p and h.get("land"):
        d = .0008
        box = f"BBOX(geom,{p[0] - d * .7},{p[1] - d},{p[0] + d * .7},{p[1] + d}) AND contenance BETWEEN {h['land'] * .98:.0f} AND {h['land'] * 1.02:.0f}"
        if any(on_plot(p, x) for x in plots(box)):
            found.append("plot size")
    return found


def settle(rows, h):
    """The one address other clues point to -> (certificate, status, clues), or None when none or several do."""
    best = {}
    for r in rows:
        k = clues(r, h)
        if k and len(k) > len(best.get(address(r), (0, []))[1]):
            best[address(r)] = (r, k)
    top = max((len(k) for _, k in best.values()), default=0)
    first = [x for x in best.values() if len(x[1]) == top]
    return (first[0][0], "address" if top > 1 else "probable", first[0][1]) if len(first) == 1 else None


def find(h, centre, department):
    """-> (certificate, status, clues) or (None, reason, [])"""
    surface, conso, ges, day = h["surface"], h["conso"], h["ges"], h.get("dpe_date")
    figures = f"conso_5_usages_par_m2_ep:[{conso * .98 - 1:.1f} TO {conso * 1.02 + 1:.1f}] AND emission_ges_5_usages_par_m2:[{ges - 1} TO {ges + 1}]"
    size = max(3, .02 * surface)
    sized = f"{figures} AND surface_habitable_logement:[{surface - size:.1f} TO {surface + size:.1f}]"
    if day:
        d = date.fromisoformat(day)
        a, b = d - timedelta(days=4), d + timedelta(days=7)
        dates = f"(date_etablissement_dpe:[{a} TO {b}] OR date_visite_diagnostiqueur:[{a} TO {b}])"
        dated = query(f"{dates} AND {figures}", centre)
        hit, how = choose(dated, surface, conso, ges, True)
        if hit:
            return hit, how, []
        # some certificates were never geocoded, so a search around the town misses them
        rows = [r for r in query(f"{dates} AND {sized}") if not r.get("_geopoint") and str(r.get("code_postal_brut") or "").startswith(department)]
        hit, how = choose(rows, surface, conso, ges, True)
        if hit:
            return hit, how, []
        # same day and same figures: the certificate may leave out an attic or a flat the ad counts
        twin = [r for r in dated if r["date_etablissement_dpe"] == day and r.get("surface_habitable_logement") and abs(r["surface_habitable_logement"] - surface) <= .35 * surface
                and error({**r, "surface_habitable_logement": surface}, surface, conso, ges) <= 1]
        if len({address(r) for r in twin}) == 1:
            k = clues(twin[0], h)
            return twin[0], "address" if k else "probable", k
        # the ad may carry the date of the visit or of an older certificate: trust the figures only if another clue agrees
        near = [r for r in query(sized, centre) if None not in (r.get("surface_habitable_logement"), r.get("emission_ges_5_usages_par_m2")) and error(r, surface, conso, ges) <= 2]
        return settle(near, h) or (None, "no certificate with that date yet (the register can lag a few weeks)", [])
    rows = query(sized, centre)
    hit, how = choose(rows, surface, conso, ges, False, h.get("year"))
    if hit:
        k = clues(hit, h)
        # two houses can share energy figures and a round plot size, so the plot alone does not confirm
        return hit, "address" if set(k) - {"plot size"} else how, k
    close = [r for r in rows if None not in (r.get("surface_habitable_logement"), r.get("emission_ges_5_usages_par_m2")) and error(r, surface, conso, ges) <= 3]
    return settle(close, h) or (None, how, [])


def find_by_plot(h, insee, plot_list):
    """No energy match: a plot of exactly that size holding a certificate with the same floor area and class."""
    if not (h.get("surface") and h.get("dpe") and plot_list):
        return None
    lats, lngs = [p[0][0] for p in plot_list], [p[0][1] for p in plot_list]
    rows = query(f"code_insee_ban:{insee} AND surface_habitable_logement:[{h['surface'] * .985:.1f} TO {h['surface'] * 1.015:.1f}]")
    fits = {}
    for r in rows:
        c, g, p = r.get("conso_5_usages_par_m2_ep"), r.get("emission_ges_5_usages_par_m2"), point(r)
        if p and c and g is not None and dpe_letter(c, g) == h["dpe"] and (h.get("ges") is None or abs(g - h["ges"]) <= 1) and any(on_plot(p, x) for x in plot_list):
            fits[address(r)] = r
    return next(iter(fits.values())) if len(fits) == 1 else None


def commune(lat, lng):
    r = get("https://geo.api.gouv.fr/communes", lat=lat, lon=lng, fields="nom")
    return r[0]["nom"] if r else None


def geocode(text):
    f = get("https://data.geopf.fr/geocodage/search", q=text.replace("\n", " "), limit=1).get("features")
    return (f[0]["geometry"]["coordinates"][1], f[0]["geometry"]["coordinates"][0]) if f else (None, None)


def street_position(named, insee):
    """The first street of the town named in the ad -> (name, lat, lng) or None"""
    for n in named:
        for f in get("https://data.geopf.fr/geocodage/search", q=n, citycode=insee, limit=3).get("features") or []:
            p = f["properties"]
            if p.get("type") == "street" and same_street(p["name"], [n]):
                return p["name"], f["geometry"]["coordinates"][1], f["geometry"]["coordinates"][0]
    return None


def nearest_address(lat, lng):
    f = get("https://data.geopf.fr/geocodage/reverse", lat=lat, lon=lng, limit=1).get("features")
    return f[0]["properties"]["name"] if f else None


def placed(hit, how, note):
    lat, lng = point(hit) or geocode(address(hit))
    town = (commune(lat, lng) if lat else None) or hit.get("nom_commune_ban") or (hit.get("nom_commune_brut") or "").title()
    return dict(status=how, address=address(hit), town=town, lat=lat, lng=lng, note=note)


def locate_house(h, centre, department, insee=None, town=None):
    """h needs surface, conso, ges, dpe_date and, when known, land, year, the texts and the ad's own lat/lng."""
    h = {**h, "streets": streets(f"{h.get('title') or ''}\n{h.get('description') or ''}")}
    out = dict(status="none", address=None, town=None, lat=None, lng=None, note=None)
    if h.get("conso") and h.get("ges") is not None and h.get("surface"):
        hit, how, also = find(h, centre, department)
        if hit and how == "probable" and not also and insee and norm(town) not in norm(address(hit)):
            out["note"] = f"could be: {address(hit)}"  # figures alone are too thin to send a house to another town
        elif hit:
            return placed(hit, how, f"energy certificate {hit['numero_dpe']}" + (f", same {' and '.join(also)}" if also else ""))
        else:
            out["note"] = how
    else:
        out["note"] = "the ad gives no exact energy figures"
    if h.get("geo") == "street" and h.get("lat"):
        return dict(status="seller", address=None, town=commune(h["lat"], h["lng"]), lat=h["lat"], lng=h["lng"], note="street entered by the seller")
    if not insee:
        return out
    same = plots(f"code_insee='{insee}' AND contenance={h['land']}") if h.get("land") else []
    hit = find_by_plot(h, insee, same)
    if hit:
        return placed(hit, "probable", f"energy certificate {hit['numero_dpe']}, same plot size, floor area and energy class")
    street = street_position(h["streets"], insee)
    if street:
        spot = street[1:]
        if h.get("geo") == "area" and h.get("lat") and metres((h["lat"], h["lng"]), spot) <= 1000:
            spot = h["lat"], h["lng"]  # on a long street the ad's pin is closer than the middle of the street
        return dict(status="street", address=None, town=town, lat=spot[0], lng=spot[1], note=f"the ad names {street[0]}")
    if h.get("around"):  # the ad names a neighbourhood
        same = [p for p in same if metres(p[0], h["around"]) <= 1500] or same
    if 0 < len(same) <= 5:
        near = dict.fromkeys(filter(None, (nearest_address(*p) for p, _ in same)))
        out["note"] += f". Plots of exactly {h['land']} m² in {town}: near " + "; ".join(near)
    return out
