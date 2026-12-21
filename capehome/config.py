"""Settings: config.yaml (what the buyer wants) merged with towns/<town>/ (everything about the place)."""
import json
import os
from pathlib import Path

import yaml

from .parse import slug

ROOT = Path(__file__).resolve().parent.parent


def config(town=None):
    """The town comes from the argument, else the CAPEHOME_TOWN variable (set by --town), else config.yaml."""
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    key = town or os.environ.get("CAPEHOME_TOWN") or cfg["town"]
    folder = ROOT / "towns" / key
    if not (folder / "town.yaml").exists():
        known = sorted(p.parent.name for p in (ROOT / "towns").glob("*/town.yaml"))
        raise SystemExit(f"No towns/{key}/town.yaml. Known towns: {', '.join(known)}")
    t = yaml.safe_load((folder / "town.yaml").read_text())
    cfg["town"] = {k: t[k] for k in ("name", "postcode", "insee", "department", "region")} | {
        "key": key, "slug": slug(t["name"]), "communes": t.get("communes") or [slug(t["name"])]}
    cfg["centre"] = t["centre"]
    cfg["leboncoin"] = t.get("leboncoin") or {}
    cfg["database"] = ROOT / (t.get("database") or f"data/{key}.db")
    extra = t.get("portal_options") or {}
    cfg["portals"] = [{**p, "options": {**(p.get("options") or {}), **(extra.get(p["reader"]) or {})}}
                      for p in cfg["portals"] + (t.get("portals") or []) if p["reader"] not in (t.get("skip_portals") or [])]
    borders = folder / "quartiers.json"
    cfg["places"] = {"districts": t.get("districts") or [], "nearby": t.get("nearby") or [],
                     "quartiers": json.loads(borders.read_text()) if borders.exists() else {}}
    return cfg
