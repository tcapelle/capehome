import json
"""Transparent scoring: location, garden, budget, style. Every number shown on the dashboard comes from here."""
import math
import re
import tomllib
from pathlib import Path

from .parse import norm

ROOT = Path(__file__).resolve().parent.parent

# Neighbourhood centres (OpenStreetMap). Order matters: most specific first.
DISTRICTS = [
    ("Chambéry-le-Vieux", r"chambery[- ]le[- ]vieux|^le vieux$", 45.5979, 5.9029),
    ("Hauts-de-Chambéry", r"(?:les )?hauts[- ]de[- ]chambery|chambery[- ]le[- ]haut|croix[- ]rouge", 45.5850, 5.9180),
    ("Montjay", r"montjay", 45.5679, 5.9086),
    ("Bissy", r"\bbissy\b", 45.5790, 5.8900),
    ("Les Charmettes", r"charmettes", 45.5531, 5.9297),
    ("Lémenc", r"\blemenc\b", 45.5725, 5.9257),
    ("Laurier", r"^laurier$|quartier (?:du )?laurier", 45.5645, 5.9277),
    ("Biollay", r"\bbiollay\b", 45.5597, 5.9031),
    ("Bellevue", r"quartier (?:de )?bellevue|colline de bellevue", 45.5607, 5.9188),
    ("Mérande", r"\bmerande\b", 45.5701, 5.9291),
    ("Faubourg Montmélian", r"faubourg montmelian", 45.5663, 5.9310),
    ("Centre-ville", r"hyper[- ]?centre|plein centre|coeur (?:de |du )?(?:la )?(?:ville|chambery|centre)|centre historique|\bcentre[- ]ville\b", 45.5666, 5.9229),
]
# Agencies file houses in these towns under "Chambéry 73000".
TOWNS = """aix-les-bains apremont barberaz barby bassens bugey challes-les-eaux chignin cognin curienne drumettaz hauteville
jacob-bellecombette la-motte-servolex la-ravoire la-rochette le-bourget-du-lac les-mollettes montagnole montmelian myans porte-de-savoie
saint-alban-leysse saint-baldoph saint-cassin saint-jean-d'arvey saint-sulpice saint-thibaud-de-couz sainte-helene-du-lac sonnaz
verel-pragondran vimines viviers-du-lac voglans""".split()
TOWN_RE = "|".join(t.replace("-", "[- ]") for t in TOWNS)

CENTRE = r"(?:centre[- ]ville|(?:hyper[- ]?|plein )?centre|coeur de (?:la )?ville|coeur de chambery|centre historique)"
# "5 minutes du centre-ville" or "le centre se rejoint en quelques minutes" is not the centre.
NEAR = re.compile(r"(?:proche|proximite|pres|minutes?|mn|min|acces|pas|distance|portes|rejoindre|km|metres|rapide)\b[^.!?]{0,60}?" + CENTRE
                  + "|" + CENTRE + r"[^.!?]{0,40}(?:rejoint|accessible|minutes|a pied)")
WALK = re.compile(r"(\d{1,2})\s*(?:minutes?|min|mn)\.? a pied (?:du|de l')\s*(?:hyper[- ]?)?(?:centre|coeur)")


def town(d):
    """The other town this ad is really in, or None."""
    title, desc = norm(d.get("title")), norm(d.get("description"))
    title = re.sub(r"(?:limite|proche|pres de|vers)\s+(?:" + TOWN_RE + ")", " ", title)
    m = (re.search(rf"\b({TOWN_RE})\b", title)
         or re.search(rf"(?:situee?s?|implantee?|hauteurs|commune|vous propose)\s*:?\s*(?:(?:a|au|aux|de|sur|dans)\s+)*({TOWN_RE})\b", desc))
    if not m and d.get("district"):
        m = re.fullmatch(rf"({TOWN_RE})", norm(d["district"]))
    return m.group(1).replace(" ", "-") if m else None


def config():
    return tomllib.loads((ROOT / "config.toml").read_text())


def km(a, b, c, d):
    p = math.pi / 180
    h = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def locate(h, cfg):
    """-> (lat, lng, precision, district). Street positions beat a named district, which beats an agency's vague pin."""
    loc = h.get("loc") or {}
    if loc.get("lat"):
        return loc["lat"], loc["lng"], loc["status"], None
    text = NEAR.sub(" ", norm(" ".join(filter(None, [h.get("title"), h.get("description")]))))
    named = h.get("district")
    hit = None
    for source in (norm(named) if named else "", norm(h.get("title")), text):
        hit = next((x for x in DISTRICTS if re.search(x[1], NEAR.sub(" ", source))), None)
        if hit:
            break
    name = hit[0] if hit else named
    if h.get("geo") == "street" and h.get("lat"):
        return h["lat"], h["lng"], "street", name
    if hit:
        return hit[2], hit[3], "district", name
    if h.get("geo") == "area" and h.get("lat"):
        return h["lat"], h["lng"], "area", name
    return None, None, "unknown", name


QUARTIERS = json.loads((Path(__file__).parent / "quartiers.json").read_text())  # INSEE IRIS boundaries of Chambéry


def quartier(lat, lng):
    """The official Chambéry neighbourhood a point falls in."""
    if lat is None:
        return None
    for name, rings in QUARTIERS.items():
        for ring in rings:
            inside = False
            for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
                if (y1 > lat) != (y2 > lat) and lng < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                    inside = not inside
            if inside:
                return name
    return None


def walk_km(h):
    """'10 minutes à pied du centre' -> 0.8 km"""
    m = WALK.search(norm(h.get("description")))
    return int(m.group(1)) * .08 if m else None


def works(h, cfg):
    """-> (€ per m², label). Reads the ad's own words, with a floor for F/G houses."""
    w = cfg["works_per_m2"]
    t = norm(" ".join(filter(None, [h.get("title"), h.get("description")])))
    c = norm(h.get("condition"))
    if re.search(r"a renover|renovation (?:complete|totale|integrale)|entierement a (?:renover|rehabiliter)|a rehabiliter|gros travaux", t) or "a renover" in c:
        k, label = "full", "à rénover"
    elif re.search(r"travaux[^.]{0,70}(?:a|sont a) prevoir|prevoir (?:des |quelques )?travaux|travaux de renovation", t) or "travaux" in c:
        k, label = "partial", "travaux à prévoir"
    elif re.search(r"rafraichi|remise? au gout|moderniser|a personnaliser|remettre au gout", t):
        k, label = "refresh", "à rafraîchir"
    elif re.search(r"(?:entierement|completement|integralement|totalement|recemment|ete) (?:renove|refait)|renovee? (?:en|avec)|refaite? a neuf|tres bon etat|parfait etat|aucun travaux", t) or c in ("renove", "tres bon etat", "etat neuf"):
        k, label = "done", "bon état / rénové"
    elif h.get("dpe") in ("A", "B") or (h.get("year") or 0) >= 2000:
        k, label = "done", "récent"
    else:
        k, label = "unknown", "état non précisé"
    rate = w[k]
    if h.get("dpe") in ("F", "G") and rate < w["dpe_fg_minimum"]:
        rate, label = w["dpe_fg_minimum"], f"{label}, DPE {h['dpe']}"
    return rate, label


def score(h, cfg):
    W, out = cfg["weights"], {}
    lat, lng, precision, district = locate(h, cfg)
    dist = round(km(lat, lng, cfg["centre"]["lat"], cfg["centre"]["lng"]), 2) if lat else None
    if precision in ("area", "unknown") and walk_km(h):
        dist, precision = round(walk_km(h), 2), "walk"
    # full marks within 600 m, none beyond 3.5 km
    loc = 0.25 if dist is None else max(0, min(1, (3.5 - dist) / 2.9))

    land = h.get("land")
    if land:
        garden = max(0.0, min(1, (land - 50) / 750))
    else:
        mentions = h.get("has_garden") or re.search(r"\bjardin\b|\bterrain\b", norm(h.get("description")))
        garden = 0.35 if mentions else 0.0

    rate, works_label = works(h, cfg)
    works_cost = round(rate * (h.get("surface") or 0), -3)
    notary = round(h["price"] * cfg["budget"]["notary_rate"], -3)
    total = h["price"] + notary + works_cost
    ratio = total / cfg["budget"]["total"]
    # full marks at 70% of the budget, half at 100%, none at 120%
    budget = 1 if ratio <= .7 else (1 - (ratio - .7) / .6 if ratio <= 1 else max(0, .5 - (ratio - 1) / .4))

    style = h.get("style_score")
    parts = {"location": loc * W["location"], "garden": garden * W["garden"], "budget": budget * W["budget"],
             "style": (style / 10 if style is not None else .5) * W["style"]}
    out.update(lat=lat, lng=lng, precision=precision, district=district, distance_km=dist, notary=notary, works=works_cost,
               works_rate=rate, works_label=works_label, total=total, over_budget=total > cfg["budget"]["total"],
               parts={k: round(v, 1) for k, v in parts.items()}, score=round(sum(parts.values())))
    return out


def in_scope(d, cfg):
    s = cfg["search"]
    t = norm(" ".join(filter(None, [d.get("title"), d.get("description")])))
    if not d.get("price") or not s["min_price"] <= d["price"] <= s["max_price"]:
        return False
    if not d.get("surface") or d["surface"] < s["min_surface"]:
        return False
    return not re.search(r"\bviager\b|bouquet|tiny house|mobil[- ]?home", t)
