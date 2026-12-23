"""Notaires de France (official portal of French notaries)"""
import json

from ..parse import slug, to_int
from .base import fill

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
