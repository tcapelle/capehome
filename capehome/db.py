import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from .config import config
from .parse import dpe_letter, slug
from .photos import gallery, read_all
from .score import quartier, town

FIELDS = ["source", "source_id", "url", "title", "description", "price", "surface", "land", "rooms", "bedrooms", "dpe", "year",
          "lat", "lng", "geo", "district", "city", "agency", "private", "condition", "posted", "has_garden", "photos", "conso", "ges", "dpe_date", "detail_v"]
DETAIL_VERSION = 3  # raise it to make the next refresh read every detail page again
OFFICIAL_TOWN = {"Notaires de France"}  # portals whose town comes from an official register, not the seller
LOC = ["status", "address", "town", "lat", "lng", "note", "checked", "clues"]
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS houses(id INTEGER PRIMARY KEY, first_seen TEXT,
  style_score REAL, style_note TEXT);
-- what the buyer decided. The dashboard only writes here; everything else is market data written by the refresh
CREATE TABLE IF NOT EXISTS choices(house_id INTEGER PRIMARY KEY, status TEXT NOT NULL DEFAULT 'new', notes TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS listings({",".join(f'"{f}"' for f in FIELDS)}, house_id INTEGER REFERENCES houses(id),
  first_seen TEXT, last_seen TEXT, gone_at TEXT, PRIMARY KEY(source, source_id));
CREATE TABLE IF NOT EXISTS prices(source TEXT, source_id TEXT, price INTEGER, at TEXT);
-- one row each time a refresh sees an ad: the material for price-history charts
CREATE TABLE IF NOT EXISTS sightings(source TEXT, source_id TEXT, at TEXT, price INTEGER);
CREATE INDEX IF NOT EXISTS sightings_ad ON sightings(source, source_id);
-- what each picture looks like, to show it once even when five agencies post it
CREATE TABLE IF NOT EXISTS photos(url TEXT PRIMARY KEY, print TEXT, width INTEGER, height INTEGER);
CREATE TABLE IF NOT EXISTS runs(source TEXT, at TEXT, ok INTEGER, found INTEGER, added INTEGER, error TEXT);
"""


def connect(path=None):
    path = path or config()["database"]
    if str(path) != ":memory:":
        path.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(path, timeout=30)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    for table, cols in (("listings", FIELDS), ("houses", [f"loc_{k}" for k in LOC])):
        have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
        for col in cols:
            if col not in have:
                c.execute(f'ALTER TABLE {table} ADD COLUMN "{col}"')
    if "status" in {r["name"] for r in c.execute("PRAGMA table_info(houses)")}:  # databases from before choices had their own table
        c.execute("""INSERT OR IGNORE INTO choices SELECT id, coalesce(status, 'new'), coalesce(notes, '') FROM houses
                     WHERE coalesce(status, 'new') != 'new' OR coalesce(notes, '') != ''""")
        for col in ("status", "notes"):
            c.execute(f"ALTER TABLE houses DROP COLUMN {col}")
        c.commit()
    if not c.execute("SELECT 1 FROM sightings LIMIT 1").fetchone():  # databases from before sightings were kept
        c.execute("INSERT INTO sightings SELECT source, source_id, at, price FROM prices")
        c.execute("""INSERT INTO sightings SELECT source, source_id, last_seen, price FROM listings
                     WHERE price IS NOT NULL AND last_seen > first_seen""")
        c.commit()
    return c


def choose(c, house_id, **values):
    """Save the buyer's status or notes for a house."""
    c.execute("INSERT OR IGNORE INTO choices(house_id) VALUES(?)", (house_id,))
    for k in values.keys() & {"status", "notes"}:
        c.execute(f"UPDATE choices SET {k}=? WHERE house_id=?", (values[k], house_id))
    c.commit()


def now():
    return datetime.now().isoformat(timespec="seconds")


def same_house(a, b):
    """The same house advertised twice: same size, close price, and nothing that contradicts it."""
    if not (a["price"] and b["price"] and a["surface"] and b["surface"]):
        return False
    if abs(a["surface"] - b["surface"]) > 2 or abs(a["price"] - b["price"]) / max(a["price"], b["price"]) > .07:
        return False
    if a["conso"] and a["conso"] == b["conso"] and a["ges"] == b["ges"]:
        return True  # identical energy certificate figures: agencies count rooms differently, the certificate does not lie
    if a["land"] and b["land"] and abs(a["land"] - b["land"]) > max(10, .05 * a["land"]):
        return False
    if a["rooms"] and b["rooms"] and abs(a["rooms"] - b["rooms"]) > 1:
        return False
    return not (a["dpe"] and b["dpe"] and a["dpe"] != b["dpe"])


def save(c, source, items, complete=True):
    """Upsert one source's ads. Ads it no longer shows are marked gone, unless the read was partial."""
    t, added, seen = now(), 0, []
    for d in items:
        d = {**{f: None for f in FIELDS}, **d, "source": source}
        d["source_id"] = str(d["source_id"])
        seen.append(d["source_id"])
        d["photos"] = json.dumps(d["photos"]) if d["photos"] else None
        if d["description"]:
            d["detail_v"] = DETAIL_VERSION
        if d["conso"] and d["ges"] is not None:
            d["dpe"] = dpe_letter(d["conso"], d["ges"])
        old = c.execute("SELECT * FROM listings WHERE source=? AND source_id=?", (source, d["source_id"])).fetchone()
        if old:
            vals = {f: d[f] if d[f] is not None else old[f] for f in FIELDS}
            c.execute(f"""UPDATE listings SET {",".join(f'"{f}"=?' for f in FIELDS)}, last_seen=?, gone_at=NULL
                          WHERE source=? AND source_id=?""", [*vals.values(), t, source, d["source_id"]])
        else:
            match = next((r for r in c.execute("SELECT * FROM listings") if same_house(d, r) and (r["source"] != source or r["gone_at"] or (d["land"] and d["land"] == r["land"]))), None)
            hid = match["house_id"] if match else c.execute("INSERT INTO houses(first_seen) VALUES(?)", (t,)).lastrowid
            c.execute(f"""INSERT INTO listings({",".join(f'"{f}"' for f in FIELDS)},house_id,first_seen,last_seen,gone_at) VALUES({','.join('?' * (len(FIELDS) + 4))})""", [*(d[f] for f in FIELDS), hid, t, t, None])
            added += 1
        if d["price"] and (not old or old["price"] != d["price"]):
            c.execute("INSERT INTO prices VALUES(?,?,?,?)", (source, d["source_id"], d["price"], t))
        price = d["price"] or (old["price"] if old else None)
        if price:
            c.execute("INSERT INTO sightings VALUES(?,?,?,?)", (source, d["source_id"], t, price))
    if complete and seen:
        c.execute(f"UPDATE listings SET gone_at=? WHERE source=? AND gone_at IS NULL AND source_id NOT IN ({','.join('?' * len(seen))})", [t, source, *seen])
    c.execute("INSERT INTO runs VALUES(?,?,1,?,?,NULL)", (source, t, len(seen), added))
    c.commit()
    return len(seen), added


def merge_duplicates(c):
    """Join houses that turned out to be the same one (e.g. once a portal gave the energy figures). Keeps the older record."""
    rows = [dict(r) for r in c.execute("SELECT * FROM listings ORDER BY house_id")]
    joined = 0
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a["house_id"] != b["house_id"] and same_house(a, b) and a["conso"]:
                keep, drop = sorted((a["house_id"], b["house_id"]))
                k, d = (c.execute("SELECT * FROM houses WHERE id=?", (x,)).fetchone() for x in (keep, drop))
                mine = {r["house_id"]: r for r in c.execute("SELECT * FROM choices WHERE house_id IN (?,?)", (keep, drop))}
                if drop in mine:
                    ours, theirs = mine.get(keep), mine[drop]
                    choose(c, keep, status=ours["status"] if ours and ours["status"] != "new" else theirs["status"],
                           notes="\n".join(filter(None, [ours and ours["notes"], theirs["notes"]])))
                    c.execute("DELETE FROM choices WHERE house_id=?", (drop,))
                c.execute("""UPDATE houses SET style_score=?, style_note=? WHERE id=?""",
                          (k["style_score"] if k["style_score"] is not None else d["style_score"], k["style_note"] or d["style_note"], keep))
                c.execute("UPDATE listings SET house_id=? WHERE house_id=?", (keep, drop))
                c.execute("DELETE FROM houses WHERE id=?", (drop,))
                for r in rows:
                    if r["house_id"] == drop:
                        r["house_id"] = keep
                joined += 1
    c.commit()
    return joined


def failed(c, source, error):
    c.execute("INSERT INTO runs VALUES(?,?,0,0,0,?)", (source, now(), str(error)[:300]))
    c.commit()


def houses(c, cfg):
    """One merged, scored record per house."""
    from .score import in_scope, score
    groups = {}
    for r in c.execute("SELECT * FROM listings ORDER BY first_seen"):
        groups.setdefault(r["house_id"], []).append(dict(r))
    # an agency pin shared by several houses is just a default position
    pins = {}
    for ls in groups.values():
        for l in ls:
            if l["geo"] == "area":
                pins.setdefault((l["source"], l["lat"], l["lng"]), set()).add(l["house_id"])
    history = {}
    for r in c.execute("SELECT * FROM prices ORDER BY at"):
        history.setdefault((r["source"], r["source_id"]), []).append([r["at"][:10], r["price"]])
    prints = {r["url"]: (r["print"], r["width"], r["height"]) for r in c.execute("SELECT * FROM photos")}
    out, communes = [], cfg["town"]["communes"]
    for h in c.execute("""SELECT h.*, coalesce(m.status, 'new') status, coalesce(m.notes, '') notes
                         FROM houses h LEFT JOIN choices m ON m.house_id = h.id"""):
        ls = groups.get(h["id"], [])
        for l in ls:
            l["photos"] = json.loads(l["photos"] or "[]")
            if l["geo"] == "area" and len(pins[(l["source"], l["lat"], l["lng"])]) > 1:
                l["lat"] = l["lng"] = l["geo"] = None
        live = [l for l in ls if not l["gone_at"]]
        pool = live or ls
        if not any(in_scope(l, cfg) for l in pool):
            continue
        # private ads first (no fees), then the richest ad
        pool.sort(key=lambda l: (not l["private"], -len(l["description"] or ""), -len(l["photos"])))
        m = {f: next((l[f] for l in pool if l[f] not in (None, "", [])), None) for f in FIELDS}
        located = next((l for l in pool if l["geo"] == "street"), None) or next((l for l in pool if l["geo"]), None)
        m.update({k: located[k] if located else None for k in ("lat", "lng", "geo")})
        m["price"] = min(l["price"] for l in pool if l["price"])
        m["description"] = max((l["description"] or "" for l in pool), key=len)
        by_photos = sorted(ls, key=lambda l: (bool(l["gone_at"]), -len(l["photos"])))
        m["photos"] = gallery([(l["source"], l["photos"]) for l in by_photos], prints)
        cert = next((l for l in pool if l["conso"] and l["dpe_date"]), None) or next((l for l in pool if l["conso"]), None)
        if cert:
            m.update({k: cert[k] for k in ("conso", "ges", "dpe_date", "dpe")})
        m["loc"] = {k: h[f"loc_{k}"] for k in LOC}
        said = next((t for t in (town(l, cfg) for l in pool) if t), None) or (None if slug(m["city"]) in communes else "ailleurs")
        official = next((l["city"] for l in pool if l["source"] in OFFICIAL_TOWN), None)
        if m["loc"]["town"] or official:  # proven, whatever the ad claims
            m["loc"]["town"] = m["loc"]["town"] or official
            m["place"], m["town"] = ("in" if slug(m["loc"]["town"]) in communes else "out"), m["loc"]["town"]
        elif said:
            m["place"], m["town"] = ("in" if said in communes else "out"), None if said == "ailleurs" else said.title()
        else:
            m["place"], m["town"] = "check", None
        first = [history[(l["source"], l["source_id"])][0] for l in ls if history.get((l["source"], l["source_id"]))]
        m["first_price"] = min(first)[1] if first else m["price"]
        m["listed_since"] = min([l["posted"][:10] for l in ls if l["posted"]] + [h["first_seen"][:10]])
        m["days_listed"] = (datetime.now() - datetime.fromisoformat(m["listed_since"])).days
        best = max((history.get((l["source"], l["source_id"]), []) for l in pool), key=len)
        m.update(id=h["id"], first_seen=h["first_seen"], last_seen=max(l["last_seen"] for l in pool), status=h["status"], notes=h["notes"], style_score=h["style_score"],
                 style_note=h["style_note"], private=any(l["private"] for l in pool), gone=not live, price_history=best,
                 price_drop=max(0, best[0][1] - best[-1][1]) if best else 0,
                 ads=[dict(source=l["source"], url=l["url"], price=l["price"], agency=l["agency"], private=bool(l["private"])) for l in pool])
        m["ad_position"] = {k: m[k] for k in ("lat", "lng", "geo")}
        m.update(score(m, cfg))
        m["quartier"] = quartier(m["lat"], m["lng"], cfg) if m["place"] == "in" else None
        out.append(m)
    return sorted(out, key=lambda x: -x["score"])


def locate(c, cfg, again_after_days=3):
    """Look up the real position of every house not settled yet: again after a few days (new certificates reach the
    register with a delay), and at once when an ad brought a new clue."""
    from datetime import timedelta
    from .register import VERSION, locate_house
    limit, done = (datetime.now() - timedelta(days=again_after_days)).isoformat(), 0
    centre, t = (cfg["centre"]["lat"], cfg["centre"]["lng"]), cfg["town"]
    trust = {None: 0, "none": 0, "street": 1, "probable": 2, "seller": 2, "address": 3}
    todo = []
    for h in houses(c, cfg):
        l, pin = h["loc"], h["ad_position"]
        known = json.dumps([VERSION, *(h[k] for k in ("surface", "land", "conso", "ges", "dpe_date", "dpe", "year")), pin["lat"], pin["lng"]])
        if not (h["gone"] or l["status"] == "address" or (l["checked"] and l["checked"] > limit and l["clues"] == known)):
            todo.append((h, known))
    # plots and streets are only searched in the town itself, so skip that for a house the ad places elsewhere
    look = lambda x: locate_house({**x[0], **x[0]["ad_position"], "around": (x[0]["lat"], x[0]["lng"]) if x[0]["precision"] == "district" else None}, centre, t["department"]["code"], t["insee"] if x[0]["place"] != "out" else None, t["name"])
    with ThreadPoolExecutor(3) as pool:
        for (h, known), new in zip(todo, pool.map(look, todo)):
            if trust[new["status"]] < trust[h["loc"]["status"]]:  # never trade a better position for a weaker one
                new = h["loc"]
            c.execute(f"UPDATE houses SET {','.join(f'loc_{k}=?' for k in LOC)} WHERE id=?",
                      [*(new[k] for k in ("status", "address", "town", "lat", "lng", "note")), now(), known, h["id"]])
            c.commit()
            done += 1
    return done


def read_photos(c, cfg):
    """Look once at each picture of the houses advertised several times, so the gallery can drop the copies."""
    wanted = {h["id"] for h in houses(c, cfg) if h["place"] != "out" and h["status"] != "rejected" and not h["gone"]}
    known, urls = {r["url"] for r in c.execute("SELECT url FROM photos")}, {}
    for r in c.execute("SELECT house_id, photos FROM listings WHERE photos IS NOT NULL"):
        if r["house_id"] in wanted:
            urls.setdefault(r["house_id"], []).append(json.loads(r["photos"]))
    todo = list(dict.fromkeys(u for ads in urls.values() if len(ads) > 1 for ad in ads for u in ad if u not in known))
    done = 0
    for row in read_all(todo):
        c.execute("INSERT OR REPLACE INTO photos VALUES(?,?,?,?)", row)
        c.commit()  # keep what was read if the run is interrupted
        done += 1
    return done, len(todo)


def timeline(c, house_id):
    """Every ad of one house, with each price it was seen at: the data behind the price chart."""
    out = []
    for l in c.execute("SELECT source, source_id, url, agency, private, posted, first_seen, last_seen, gone_at, price FROM listings WHERE house_id=? ORDER BY first_seen", (house_id,)):
        pts = [[r["at"], r["price"]] for r in c.execute("SELECT at, price FROM sightings WHERE source=? AND source_id=? ORDER BY at", (l["source"], l["source_id"]))]
        out.append({**dict(l), "private": bool(l["private"]), "points": pts or [[l["first_seen"], l["price"]]]})
    return out
