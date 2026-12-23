import re

from capehome import db
from capehome.parse import find_dpe, find_land, to_int
from capehome.config import config
from capehome.score import locate, score, town as other_town

CFG = config("chambery")
H = dict(title="Maison", description="", price=600000, surface=150, land=500, city="Chambéry")


def test_numbers():
    assert to_int("439 900 €") == 439900 and to_int("1\u202f250\u00a0000") == 1250000 and to_int(None) is None


def test_land():
    assert find_land("implantée sur un beau terrain de 685 m², vue") == 685
    assert find_land("maison de 133 m², jardin de 1 167 m²") == 1167
    assert find_land("séjour de 41 m² et cuisine") is None


def test_dpe():
    assert find_dpe("DPE : D GES : B") == "D" and find_dpe("excessive : classe G") == "G" and find_dpe("un bien classique") is None


def test_centre_is_not_claimed_by_proximity():
    for text in ("à 5 minutes du centre-ville", "Le centre historique de Chambéry se rejoint en quelques minutes", "à proximité immédiate du centre de Chambéry"):
        assert locate({**H, "description": text}, CFG)[2] == "unknown", text
    assert locate({**H, "description": "Idéalement située au cœur de CHAMBÉRY"}, CFG)[3] == "Centre-ville"


def test_walk_time_is_a_distance():
    assert score({**H, "description": "à seulement 10 minutes à pied du centre-ville"}, CFG)["distance_km"] == 0.8


def town(d):
    return other_town(d, CFG)


def test_other_towns_are_out():
    assert town({**H, "title": "SAINT-BALDOPH - MAISON EN PIERRE"})
    assert town({**H, "description": "Sur les hauteurs de Saint-Alban-Leysse, superbe propriété"})
    assert not town({**H, "description": "à 5 minutes de Cognin et des commerces"})
    assert town({**H, "district": "vimines"}) == "vimines" and not town(H)


def test_budget_counts_works():
    ok, wreck = score({**H, "description": "entièrement rénovée"}, CFG), score({**H, "description": "maison à rénover"}, CFG)
    assert wreck["works"] > ok["works"] and wreck["parts"]["budget"] < ok["parts"]["budget"]
    assert score({**H, "price": 850000, "surface": 250, "dpe": "E"}, CFG)["over_budget"]


def ad(i, **k):
    return {**H, "source_id": i, "url": f"http://x/{i}", "photos": ["p"], **k}


def test_ad_label_is_never_enough():
    c = db.connect(":memory:")
    db.save(c, "A", [ad(1), ad(2, surface=100, title="SAINT-BALDOPH - MAISON"), ad(3, surface=120), ad(4, surface=180)])
    c.execute("UPDATE houses SET loc_status='address', loc_town='Cognin', loc_lat=45.57, loc_lng=5.90 WHERE id=3")
    c.execute("UPDATE houses SET loc_status='address', loc_town='Chambéry', loc_lat=45.562, loc_lng=5.9244 WHERE id=4")
    assert {h["id"]: h["place"] for h in db.houses(c, CFG)} == {1: "check", 2: "out", 3: "out", 4: "in"}


def test_merge_history_and_disappearance():
    c = db.connect(":memory:")
    db.save(c, "A", [ad(1, dpe="D"), ad(2, price=450000, surface=100)])
    db.save(c, "B", [ad(9, price=610000)])
    hs = db.houses(c, CFG)
    assert len(hs) == 2 and sorted(len(h["ads"]) for h in hs) == [1, 2]
    db.save(c, "A", [ad(1, price=570000)])
    hs = {h["surface"]: h for h in db.houses(c, CFG)}
    assert hs[150]["price_drop"] == 30000 and not hs[150]["gone"] and hs[100]["gone"]


def test_official_neighbourhoods():
    from capehome.score import quartier
    assert quartier(45.5764, 5.8925, CFG) == "Bissy"
    assert quartier(45.5666, 5.9229, CFG) == "Centre-ville" and quartier(45.55735, 5.9110, CFG) is None  # Jacob-Bellecombette


def test_every_sighting_is_kept():
    c = db.connect(":memory:")
    db.save(c, "A", [ad(1)])
    db.save(c, "A", [ad(1)])
    db.save(c, "A", [ad(1, price=580000)])
    pts = db.timeline(c, 1)[0]["points"]
    assert [p[1] for p in pts] == [600000, 600000, 580000]
    h = db.houses(c, CFG)[0]
    assert h["first_price"] == 600000 and h["days_listed"] == 0


def test_every_portal_in_config_has_a_reader():
    from capehome.portals import READERS
    assert all(p["reader"] in READERS for p in CFG["portals"]) and CFG["portals"][0]["name"] == "Notaires de France"


def test_same_certificate_means_same_house():
    c = db.connect(":memory:")
    db.save(c, "A", [ad(1, surface=173, rooms=10, conso=230, ges=51)])
    db.save(c, "B", [ad(2, surface=173, rooms=7, conso=230, ges=51)])
    assert len(db.houses(c, CFG)) == 1
    c.execute("UPDATE listings SET house_id=99 WHERE source='B'"); c.execute("INSERT INTO houses(id, first_seen) VALUES(99, '')")
    db.choose(c, 99, status="shortlist", notes="call back")
    assert db.merge_duplicates(c) == 1 and [(h["status"], h["notes"]) for h in db.houses(c, CFG)] == [("shortlist", "call back")]


def test_another_town_only_needs_its_folder():
    cfg, c = config("annecy"), db.connect(":memory:")
    db.save(c, "A", [ad(1, city="Annecy", description="Belle maison en plein centre d'Annecy"),
                     ad(2, city="Annecy", surface=100, title="CRUSEILLES - MAISON"), ad(3, city="Chambéry", surface=120)])
    c.execute("INSERT INTO houses(id, first_seen, loc_status, loc_town, loc_lat, loc_lng) VALUES(9, '2026-12-01', 'address', 'Annecy', 45.9, 6.13)")
    c.execute("UPDATE listings SET house_id=9 WHERE source_id='1'")
    hs = {h["ads"][0]["url"][-1]: h for h in db.houses(c, cfg)}
    assert {k: h["place"] for k, h in hs.items()} == {"1": "in", "2": "out", "3": "out"}
    assert hs["1"]["distance_km"] < 1 and cfg["database"] != CFG["database"]
    assert locate({**H, "description": "en plein centre d'Annecy"}, cfg)[:2] == (cfg["centre"]["lat"], cfg["centre"]["lng"])


def test_the_code_names_no_town():
    from pathlib import Path
    import capehome
    folder = Path(capehome.__file__).parent
    for f in [*folder.rglob("*.py"), folder.parent / "web" / "index.html"]:
        assert not re.search(r"chamb[ée]ry|730\d\d", f.read_text(), re.I), f.name


def test_a_house_keeps_the_date_it_was_last_confirmed():
    c = db.connect(":memory:")
    db.save(c, "A", [ad(1)])
    db.save(c, "B", [ad(9)])
    c.execute("UPDATE listings SET last_seen='2026-12-01T08:00:00' WHERE source='A'")
    c.execute("UPDATE listings SET last_seen='2026-12-20T08:00:00' WHERE source='B'")
    assert db.houses(c, CFG)[0]["last_seen"].startswith("2026-12-20")


def test_old_databases_keep_the_shortlist_and_notes(tmp_path):
    import sqlite3
    old = sqlite3.connect(tmp_path / "old.db")
    old.execute("CREATE TABLE houses(id INTEGER PRIMARY KEY, first_seen TEXT, status TEXT DEFAULT 'new', notes TEXT DEFAULT '', style_score REAL, style_note TEXT)")
    old.executemany("INSERT INTO houses(id, first_seen, status, notes) VALUES(?, '', ?, ?)", [(1, "shortlist", ""), (2, "new", "ask about the roof"), (3, "new", "")])
    old.commit()
    for _ in range(2):  # opening it again must change nothing
        rows = [tuple(r) for r in db.connect(tmp_path / "old.db").execute("SELECT * FROM choices ORDER BY house_id")]
        assert rows == [(1, "shortlist", ""), (2, "new", "ask about the roof")]


def test_a_broken_portal_does_not_stop_the_others(monkeypatch, tmp_path, capsys):
    from capehome import cli
    def broken(web, known, town, **opts):
        raise OSError("403")
    monkeypatch.setattr(cli, "READERS", {"good": lambda web, known, town, **opts: iter([ad(1)]), "broken": broken})
    portals = [{"name": n, "reader": r, "options": {}} for n, r in (("A", "broken"), ("B", "good"), ("C", "missing"))]
    cfg = {**CFG, "portals": portals, "database": tmp_path / "x.db"}
    monkeypatch.setattr(cli, "config", lambda: cfg)
    monkeypatch.setattr(db, "config", lambda: cfg)
    monkeypatch.setattr(db, "locate", lambda c, cfg: 0)
    monkeypatch.setattr(db, "read_photos", lambda c, cfg: (0, 0))
    assert cli.refresh() == 2
    out = capsys.readouterr().out
    assert "FAIL A" in out and "ok   B" in out and "no reader called 'missing'" in out
    assert len(db.houses(db.connect(), cfg)) == 1
