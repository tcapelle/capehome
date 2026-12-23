"""Leboncoin: read in the browser (scripts/leboncoin.js), then imported"""
from ..parse import find_land, to_int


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
