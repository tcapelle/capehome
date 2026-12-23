"""What every portal reader shares: a polite web client and helpers to dig facts out of a page."""
import re
import time

import requests
from bs4 import BeautifulSoup

from ..parse import find_dpe, find_land, find_year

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
