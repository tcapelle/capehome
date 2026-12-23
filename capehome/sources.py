"""One function per website. "town" is the town section of the config. Each yields plain dicts; a detail page is only fetched for ads not already known."""
import base64
import html
import json
import re
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .parse import find_dpe, find_land, find_year, first, norm, slug, to_int

UA = "capehome/0.1 (personal house search)"


class Web:
    def __init__(self, delay=1.0):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "fr-FR,fr;q=0.9"})
        self.delay = delay

    def get(self, url):
        time.sleep(self.delay)
        r = self.s.get(url, timeout=30)
        r.raise_for_status()
        if "charset" not in r.headers.get("content-type", "").lower():
            r.encoding = "utf-8"
        return r.text


def soup_text(page, selector=None):
    s = BeautifulSoup(page, "lxml")
    for t in s(["script", "style", "svg", "header", "nav", "footer", "form"]):
        t.decompose()
    node = (s.select_one(selector) if selector else None) or s
    return re.sub(r"\s+", " ", node.get_text(" ")).strip()


def uniq(xs):
    return list(dict.fromkeys(x for x in xs if x))


def between(text, start, *ends):
    """Text after `start` up to the nearest of `ends`."""
    i = text.find(start)
    if i < 0:
        return ""
    out = text[i + len(start):]
    cuts = [out.find(e) for e in ends if out.find(e) > 0]
    return out[:min(cuts)].strip() if cuts else out.strip()


def energy(d, text):
    """Exact figures, used to find the house's certificate in the public register."""
    m = re.search(r"(\d{2,4})\s*kWh.{0,60}?(\d{1,3})\s*\*?\s*kg", text, re.S)
    if m:
        d["conso"], d["ges"] = int(m[1]), int(m[2])


def fill(d, text):
    d.setdefault("land", None)
    d["land"] = d["land"] or find_land(text)
    d["dpe"] = d.get("dpe") or find_dpe(text)
    d["year"] = d.get("year") or find_year(text)
    return d


# --- Castel -----------------------------------------------------------------
def castel(web, known, town, **opts):
    seen = set()
    for page in range(1, 8):
        s = BeautifulSoup(web.get(f"https://castel-immobilier.fr/fr/ventes?page={page}"), "lxml")
        items = [li for li in s.select("li.property") if li.get("data-property-id") not in seen]
        if not items:
            break
        for li in items:
            pid = li["data-property-id"]
            seen.add(pid)
            href = li.a["href"]
            if f"+maison+{town['slug']}+" not in href:
                continue
            url = urljoin("https://castel-immobilier.fr", href)
            val = lambda c: to_int(li.select_one(c).get_text() if li.select_one(c) else None)
            d = dict(source_id=pid, url=url, city=town["name"], agency="Castel Immobilier",
                     price=val("li.price"), rooms=val("li.room"), surface=val("li.area"),
                     photos=uniq(i.get("data-src") for i in li.select("img")))
            if pid not in known:
                page_html = web.get(url)
                t = soup_text(page_html)
                d["title"] = t.split(" fr Facebook")[0][:140]
                d["description"] = between(t, "Médias Contact", "Sommaire Référence") or between(t, "Contact ", "Mentions légales")
                d["bedrooms"] = to_int(first(r"(\d+)\s+chambres", t))
                label = " ".join(re.sub(r"<[^>]+>", " ", base64.b64decode(b).decode("utf8", "replace")) for b in re.findall(r"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)", page_html))
                energy(d, re.sub(r"\s+", " ", label))
                fill(d, between(t, "Médias Contact", "Contactez l'agence") or t)
            yield d


# --- LeSiteImmo (aggregates many agencies) ----------------------------------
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


# --- Laforêt ------------------------------------------------------------------
def laforet(web, known, town, **opts):
    t = web.get(f"https://www.laforet.com/ville/achat-maison-{town['slug']}-{town['postcode']}")
    s = BeautifulSoup(t, "lxml")
    for a in s.select(f'a[href*="/acheter/{town["slug"]}/maison-"]'):
        url = a["href"].split("#")[0]
        if not a.h3:
            continue
        card = re.sub(r"\s+", " ", a.get_text(" "))
        pid = url.rsplit("-", 1)[1]
        d = dict(source_id=pid, url=url, city=town["name"], agency="Laforêt", title="Maison " + between(card, f"({town['postcode']})", "Cheminée", "Surf.")[:60],
                 price=to_int(first(r"([\d\s\u00a0\u202f]{6,})€", card)), surface=to_int(first(r"(\d+) m²", card)),
                 rooms=to_int(first(r"(\d+) pièce", card)), bedrooms=to_int(first(r"(\d+) chambre", card)),
                 land=to_int(first(r"terrain\s*:\s*([\d\s\u00a0\u202f]+)", card)))
        if pid not in known:
            p = web.get(url)
            x = soup_text(p)
            d["description"] = between(x, " Description ", "Honoraires à la charge", "Mentions légales")
            d["year"] = to_int(first(r"Ann\. const\. : (\d{4})", x))
            d["photos"] = uniq(re.findall(r'https://laforetbusiness[^"\s&]+?\.jpg', p))
            m = re.search(r'lat&quot;:([\d.]+),&quot;lng&quot;:([\d.]+)', p)
            if m:
                d["lat"], d["lng"], d["geo"] = float(m[1]), float(m[2]), "area"
            fill(d, d["description"])
        yield d


# --- Square Habitat -------------------------------------------------------------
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


# --- FNAIM ------------------------------------------------------------------------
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


# --- Espaces Atypiques ------------------------------------------------------------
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


# --- Barnes -----------------------------------------------------------------------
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


# --- Orpi -------------------------------------------------------------------------
def orpi(web, known, town, **opts):
    base = "https://www.orpi.com"
    t = web.get(f"{base}/annonces-immobilieres-{town['slug']}/vente-maison/")
    for href in uniq(re.findall(r'href="(/annonce-vente-maison-[^"?]+)', t)):
        if f"-{town['slug']}-{town['postcode']}-" not in href:
            continue
        p = web.get(base + href)
        x = soup_text(p)
        d = dict(source_id=first(town["postcode"] + r"-(.+?)/?$", href), url=base + href, city=town["name"], agency="Orpi",
                 title=x[:100], price=to_int(first(r"([\d\s\u00a0\u202f]{6,})\s*€", x)),
                 surface=to_int(first(r"(\d+)(?:,\d+)?\s*m", x)), rooms=to_int(first(r"(\d+) pièces", x)),
                 description=x[:4000], photos=uniq(html.unescape(u) for u in re.findall(r'https://[^"\s]*cloudimg\.io/[^"\s]+', p)))
        yield fill(d, x)


# --- leboncoin: read in the browser (scripts/leboncoin.js), then imported ---------
def leboncoin(payload):
    for a in payload["ads"]:
        beds = to_int(a.get("b"))
        dpe = (a.get("dpe") or "").upper()
        yield dict(source_id=str(a["id"]), url=f"https://www.leboncoin.fr/ad/ventes_immobilieres/{a['id']}", city=a["city"],
                   title=a["t"], price=a["p"], surface=to_int(a.get("m2")), land=to_int(a.get("land")) or find_land(a["t"]), rooms=to_int(a.get("r")),
                   bedrooms=beds if beds and beds < 50 else None, dpe=dpe if dpe in list("ABCDEFG") else None, year=to_int(a.get("y")),
                   lat=a.get("lat"), lng=a.get("lng"), geo="street" if str(a.get("pr", "")).startswith("street") else "area",
                   district=a.get("q"), condition=a.get("c"), private=a.get("own") == "private",
                   agency=None if a.get("own") == "private" else a.get("shop"), posted=a.get("d"), description=a.get("body") or None,
                   photos=[f"https://img.leboncoin.fr/api/v1/lbcpb1/images/{i}?rule=ad-large" for i in a.get("img", [])])


# --- Notaires de France (official portal of French notaries) ---------------
NOTAIRES = "https://www.immobilier.notaires.fr/pub-services/inotr-www-annonces/v1/annonces"
STATE = {"BON_ETAT": "bon état", "TRES_BON_ETAT": "très bon état", "RENOVE": "rénové", "NEUF": "neuf",
         "RAFRAICHIR": "à rafraîchir", "TRAVAUX": "travaux à prévoir", "A_RENOVER": "à rénover", "RENOVER": "à rénover"}


def notaires(web, known, town, transactions=("VENTE", "VNI", "VAE"), departements=None, **opts):
    """Its API gives the real commune (INSEE code), so agencies' wishful labels do not apply here."""
    for dep in departements or [town["department"]["code"]]:
        page = 1
        while True:
            r = json.loads(web.get(f"{NOTAIRES}?page={page}&parPage=100&typeBiens=MAI&departements={dep}&typeTransactions={','.join(transactions)}"))
            for a in r["annonceResumeDto"]:
                if slug(a.get("communeNom")) not in town["communes"]:  # the true commune, so other towns are skipped
                    continue
                pid = str(a["annonceId"])
                d = dict(source_id=pid, url=a["urlDetailAnnonceFr"], city=a.get("communeNom"), agency="Notaire",
                         price=a.get("prixTotal") or a.get("prixAffiche"), surface=to_int(a.get("surface")), land=a.get("surfaceTerrain"),
                         rooms=a.get("nbPieces"), bedrooms=a.get("nbChambres"), posted=(a.get("dateCreation") or "")[:10] or None,
                         title=(a.get("descriptionFr") or "").split("\n")[0][:140],  # photos come from the detail page; None keeps the stored ones
                         photos=None if pid in known else [a["urlPhotoPrincipale"]] if a.get("urlPhotoPrincipale") else [],
                         dpe_date=a.get("dateRealisationDpe"))
                if a["typeTransaction"] != "VENTE":
                    d["title"] = ("Vente interactive – " if a["typeTransaction"] == "VNI" else "Enchères – ") + d["title"]
                if pid not in known:
                    x = json.loads(web.get(f"{NOTAIRES}/{pid}"))
                    m = (x.get("bien") or {}).get("maison") or {}
                    v = x.get("vente") or {}
                    desc = next((t.get("descLongue") for t in v.get("descriptions", []) if t.get("langue") == "fr"), None)
                    d.update(description=desc or a.get("descriptionFr"), conso=m.get("consommation"), ges=m.get("emissionGes"),
                             dpe=m.get("consommationClasse"), dpe_date=m.get("dateRealisationDpe"), condition=STATE.get(m.get("etat")),
                             district=None if (m.get("quartierNom") or "").startswith("PROCHE") else (m.get("quartierNom") or "").title() or None,
                             land=m.get("surfaceTerrain") or d["land"], surface=to_int(m.get("surfaceHabitable")) or d["surface"],
                             photos=[p["urlHighestResolution"] for p in v.get("multimedias", []) if p.get("urlHighestResolution")] or d["photos"])
                    if desc:
                        fill(d, desc)
                yield d
            if page >= r.get("nbPages", 1):
                break
            page += 1


# --- Bien'ici (aggregator: most agencies and networks publish here) ---------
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


# --- Figaro Immobilier (aggregator, includes networks that refuse scripts, e.g. Capifrance) ---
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


SOURCES = {"Castel": castel, "LeSiteImmo": lesiteimmo, "Laforêt": laforet, "Square Habitat": squarehabitat,
           "FNAIM": fnaim, "Espaces Atypiques": espaces_atypiques, "Barnes": barnes, "Orpi": orpi, "Notaires de France": notaires, "Bien'ici": bienici, "Figaro Immobilier": figaro}
READERS = {f.__name__: f for f in SOURCES.values()}
