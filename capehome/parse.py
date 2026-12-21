"""Text helpers shared by every source."""
import re
import unicodedata

NUM = r"(\d{1,3}(?:[\s.,\u00a0\u202f]\d{3})+|\d+)(?:[.,]\d{1,2})?"
M2 = r"\s*(?:m²|m2|m\s2|sqm)"


def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn")


def norm(s):
    return re.sub(r"\s+", " ", strip_accents(s).lower().replace("’", "'").replace("œ", "oe")).strip()


def slug(s):
    """'Aix les Bains' -> 'aix-les-bains'"""
    return norm(s).replace(" ", "-")


def to_int(s):
    if s is None or s == "":
        return None
    if isinstance(s, (int, float)):
        return int(s)
    m = re.search(NUM, str(s))
    return int(re.sub(r"\D", "", m.group(1))) if m else None


def first(pattern, text, flags=re.I):
    m = re.search(pattern, text or "", flags)
    return m.group(1) if m else None


def find_land(text):
    """Plot size in m². Ignores room sizes such as 'jardin d'hiver 12 m²'."""
    text = text or ""
    pats = [
        r"(?:surf(?:ace|\.)?\s*(?:du\s*|de\s*)?terrain|terrain|parcelle|land area[^:]{0,8})\s*:?\s*" + NUM + M2,
        r"(?:terrain|parcelle|jardin|parc)\b[^.;:\d]{0,60}?" + NUM + M2,
        NUM + M2 + r"\s*(?:de\s*)?(?:terrain|parcelle|jardin)",
    ]
    for p in pats:
        vals = [to_int(m.group(1)) for m in re.finditer(p, text, re.I)]
        vals = [v for v in vals if v and 40 <= v <= 50000]
        if vals:
            return max(vals)
    return None


def find_dpe(text):
    for p in (r"\bDPE\s*:?\s*([A-G])\b", r"classe\s*(?:[ée]nergie|[ée]nerg[ée]tique)?\s*:?\s*([A-G])\b",
              r"performance diagnostic\s+([A-G])\b", r"primaire\s+([a-g])\s*:\s*\d"):
        v = first(p, text, 0) or first(p, text)
        if v:
            return v.upper()
    return None


def dpe_letter(conso, ges):
    """The official class is the worse of consumption and emissions."""
    a = sum(conso > x for x in (70, 110, 180, 250, 330, 420))
    b = sum(ges > x for x in (6, 11, 30, 50, 70, 100))
    return "ABCDEFG"[max(a, b)]


def find_year(text):
    v = first(r"(?:construite?|construction|dat(?:ant|e)|b[âa]tie?|[ée]difi[ée]e?|ann\.? const\.?|ann[ée]e)\s*(?:de |en |:|d'environ )*\s*((?:1[6-9]|20)\d{2})\b", text)
    return int(v) if v else None
