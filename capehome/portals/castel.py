"""Castel"""
import base64
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from ..parse import first, to_int
from .base import between, energy, fill, soup_text, uniq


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
