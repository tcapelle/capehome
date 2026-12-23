import argparse
import io
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import db
from .config import ROOT, config
from .parse import strip_accents
from .portals import READERS
from .portals.base import UA, Web
from .portals.leboncoin import leboncoin


def read_portal(portal, known, town):
    """All the ads of one portal, or the error that stopped it: one broken site must not stop the others."""
    try:
        fn = READERS.get(portal.get("reader"))
        if not fn:
            raise ValueError(f"no reader called {portal.get('reader')!r} in capehome/portals/")
        return list(fn(Web(portal.get("delay", 1.0)), known, town=town, **portal["options"]))
    except Exception as e:
        return e


def refresh(only=None):
    cfg, c, problems = config(), db.connect(), 0
    portals = [p for p in cfg["portals"] if p.get("enabled", True) and (not only or p["name"] in only)]
    known = [{r[0] for r in c.execute("SELECT source_id FROM listings WHERE source=? AND gone_at IS NULL AND detail_v=?", (p["name"], db.DETAIL_VERSION))} for p in portals]
    with ThreadPoolExecutor(4) as pool:  # different sites side by side; each one still gets its own pause between pages
        for p, items in zip(portals, pool.map(read_portal, portals, known, [cfg["town"]] * len(portals))):
            name = p["name"]
            had = c.execute("SELECT count(*) FROM listings WHERE source=? AND gone_at IS NULL", (name,)).fetchone()[0]
            try:
                if isinstance(items, Exception):
                    raise items
                if not items and had:
                    raise ValueError(f"returned nothing but had {had} ads before: the page may have changed")
                bad = [i for i in items if not i.get("price") or not i.get("surface")]
                found, added = db.save(c, name, items)
                print(f"  ok   {name:18} {found:3} ads, {added} new" + (f"  ({len(bad)} without price or size)" if bad else ""), flush=True)
            except Exception as e:
                problems += 1
                db.failed(c, name, f"{type(e).__name__}: {e}")
                print(f"  FAIL {name:18} {type(e).__name__}: {e}", flush=True)
    joined = db.merge_duplicates(c)
    if joined:
        print(f"  ok   duplicates         {joined} houses joined")
    problems += locate(c)
    read, todo = db.read_photos(c, cfg)
    print(f"  ok   photos             {read} of {todo} new pictures compared")
    return problems


def locate(c):
    try:
        print(f"  ok   real locations     {db.locate(c, config())} houses checked against the energy register")
        return 0
    except Exception as e:
        db.failed(c, "Energy register", f"{type(e).__name__}: {e}")
        print(f"  FAIL real locations     {type(e).__name__}: {e}")
        return 1


def review():
    """Contact sheets of the houses whose look has not been rated yet."""
    import requests
    from PIL import Image, ImageDraw, ImageOps
    out = ROOT / "data" / "review"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.jpg"):
        f.unlink()
    todo = [h for h in db.houses(db.connect(), config()) if h["style_score"] is None and not h["style_note"] and not h["gone"] and h["photos"] and h["place"] != "out"]
    for n in range(0, len(todo), 4):
        sheet = Image.new("RGB", (1600, 4 * 330), "white")
        pen = ImageDraw.Draw(sheet)
        for row, h in enumerate(todo[n:n + 4]):
            pen.text((8, row * 330 + 6), f"HOUSE {h['id']}  {h['price']} EUR  {h['surface']} m2  land {h['land']}  {h['year'] or ''}  {strip_accents(h['district'])}", fill="black", font_size=18)
            for col, url in enumerate(p["url"] for p in h["photos"][:4]):
                try:
                    r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
                    r.raise_for_status()
                    im = ImageOps.fit(Image.open(io.BytesIO(r.content)).convert("RGB"), (395, 290))
                    sheet.paste(im, (col * 400, row * 330 + 34))
                except Exception as e:
                    print(f"  photo failed for house {h['id']}: {e}", file=sys.stderr)
        path = out / f"sheet-{n // 4 + 1:02}.jpg"
        sheet.save(path, quality=82)
        print(path, "houses", [h["id"] for h in todo[n:n + 4]])
    if not todo:
        print("Nothing to review.")


def report(hours):
    from datetime import datetime, timedelta
    since = (datetime.now() - timedelta(hours=hours)).isoformat()
    c = db.connect()
    hs = [h for h in db.houses(c, config()) if not h["gone"] and h["status"] != "rejected" and h["place"] != "out"]
    new = [h for h in hs if h["first_seen"] >= since]
    dropped = [h for h in hs if h not in new and h["price_drop"] and h["price_history"][-1][0] >= since[:10]]
    for label, group in (("NEW", new), ("PRICE DROP", dropped)):
        for h in group:
            print(f"{label} | {h['score']}/100 | {h['price']} € (project {h['total']:.0f} €{' OVER BUDGET' if h['over_budget'] else ''}) | {h['surface']} m², "
                  f"land {h['land'] or '?'} m² | {h['distance_km'] if h['distance_km'] is not None else '?'} km, {'LOCATION NOT VERIFIED' if h['place'] == 'check' else h['loc']['address'] or 'street given by seller'} | {h['title']} | {h['ads'][0]['url']}")
    if not new and not dropped:
        print("Nothing new.")
    for r in c.execute("SELECT source, at, ok, error FROM runs r WHERE at=(SELECT max(at) FROM runs WHERE source=r.source) AND (ok=0 OR at<?) GROUP BY source", (since,)):
        if r["source"] in config().get("refused", []):
            continue
        print(f"PROBLEM | {r['source']} | last tried {r['at']} | {r['error'] or 'not refreshed recently'}")


def main():
    p = argparse.ArgumentParser(prog="capehome")
    p.add_argument("--town", help="folder in towns/ to use instead of the one in config.yaml")
    s = p.add_subparsers(dest="cmd", required=True)
    r = s.add_parser("refresh", help="read every agency site"); r.add_argument("--only", nargs="*")
    i = s.add_parser("import-leboncoin", help="import the JSON from scripts/leboncoin.js"); i.add_argument("file")
    s.add_parser("review", help="make photo sheets of unrated houses")
    t = s.add_parser("style", help="save a look rating"); t.add_argument("house", type=int); t.add_argument("score", help="0-10, or 'skip'"); t.add_argument("note")
    o = s.add_parser("report", help="what is new"); o.add_argument("--hours", type=float, default=26)
    v = s.add_parser("serve", help="open the dashboard"); v.add_argument("--port", type=int, default=8473)
    a = p.parse_args()
    if a.town:
        os.environ["CAPEHOME_TOWN"] = a.town
    if a.cmd == "refresh":
        sys.exit(1 if refresh(a.only) else 0)
    elif a.cmd == "import-leboncoin":
        payload = json.loads(Path(a.file).read_text())
        if isinstance(payload, str):
            payload = json.loads(payload)
        found, added = db.save(db.connect(), "leboncoin", leboncoin(payload), complete=len(payload["ads"]) >= payload["total"])
        print(f"leboncoin: {found} ads, {added} new")
        locate(db.connect())
        db.read_photos(db.connect(), config())
    elif a.cmd == "review":
        review()
    elif a.cmd == "style":
        c = db.connect()
        val = None if a.score == "skip" else float(a.score)
        if val is not None and not 0 <= val <= 10:
            p.error("score must be between 0 and 10")
        if not c.execute("UPDATE houses SET style_score=?, style_note=? WHERE id=?", (val, a.note, a.house)).rowcount:
            p.error(f"no house {a.house}")
        c.commit()
    elif a.cmd == "report":
        report(a.hours)
    else:
        from .server import serve
        serve(a.port)
