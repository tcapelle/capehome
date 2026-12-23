"""One gallery per house. Agencies post the same pictures again and again, resized or watermarked, so each picture gets a
fingerprint (dHash: is each spot brighter than its neighbour?) and look-alikes are shown once, in the largest version."""
import io
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlsplit

import requests
from PIL import Image

from .portals.base import UA

SAME = 10  # of 128 bits; the same picture resized or recompressed differs by a few


def fingerprint(im):
    im = im.convert("L")
    wide, tall = im.resize((9, 8), Image.LANCZOS), im.resize((8, 9), Image.LANCZOS)
    w, t = list(wide.tobytes()), list(tall.tobytes())
    bits = [w[r * 9 + c] > w[r * 9 + c + 1] for r in range(8) for c in range(8)] + [t[r * 8 + c] > t[r * 8 + c + 8] for r in range(8) for c in range(8)]
    return f"{sum(b << i for i, b in enumerate(bits)):032x}"


def read(url, session):
    """-> (url, fingerprint, width, height). An empty fingerprint is a picture that no longer exists; None means try again later."""
    try:
        r = session.get(url, timeout=20)
        if r.status_code in (404, 410):
            return url, "", 0, 0
        r.raise_for_status()
        im = Image.open(io.BytesIO(r.content))
        size = im.size
        im.draft("L", (128, 128))
        return url, fingerprint(im), *size
    except Exception:
        return None


def read_all(urls):
    """Yields results. Each website is read one picture at a time; different websites in parallel."""
    hosts = {}
    for u in urls:
        hosts.setdefault(urlsplit(u).netloc, []).append(u)

    def one_host(us):
        with requests.Session() as s:
            s.headers["User-Agent"] = UA
            return [read(u, s) for u in us]
    with ThreadPoolExecutor(8) as pool:
        for job in as_completed([pool.submit(one_host, us) for us in hosts.values()]):
            yield from filter(None, job.result())


def gallery(ads, prints):
    """ads: [(source, [urls])], best first -> [{url, sources}], each picture once. prints: {url: (fingerprint, width, height)}"""
    out = []
    for source, urls in ads:
        for url in urls:
            mark, w, h = prints.get(url, (None, 0, 0))
            if mark == "":
                continue
            bits = int(mark, 16) if mark else None
            twin = next((p for p in out if p["url"] == url or (bits is not None and p["bits"] is not None and (bits ^ p["bits"]).bit_count() <= SAME)), None)
            if twin:
                if source not in twin["sources"]:
                    twin["sources"].append(source)
                if w * h > twin["area"]:
                    twin.update(url=url, area=w * h)
            else:
                out.append(dict(url=url, bits=bits, area=w * h, sources=[source]))
    return [dict(url=p["url"], sources=p["sources"]) for p in out]
