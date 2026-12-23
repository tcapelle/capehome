from capehome import register
from capehome.parse import dpe_letter
from capehome.register import choose, same_street, settle, streets


def cert(addr, s, c, g):
    return dict(adresse_ban=addr, surface_habitable_logement=s, conso_5_usages_par_m2_ep=c, emission_ges_5_usages_par_m2=g)


def test_dated_match_allows_a_different_floor_area():
    rows = [cert("37 Rue Benoît Molin", 158.4, 436.4, 97), cert("elsewhere", 96, 436, 97)]
    assert choose(rows, 150, 436, 97, True)[0]["adresse_ban"].startswith("37") and choose(rows, 150, 436, 97, True)[1] == "address"


def test_two_addresses_are_never_a_confirmation():
    rows = [cert("a", 150, 436, 97), cert("b", 150, 436, 97)]
    assert choose(rows, 150, 436, 97, True)[0] is None and choose(rows, 150, 436, 97, False)[0] is None


def test_undated_needs_a_clear_winner():
    assert choose([cert("Cognin", 127.8, 135, 28), cert("Saint-Alban", 129, 133.9, 28)], 127, 135, 28, False)[1] == "probable"
    hit, why = choose([cert("Vimines", 151.9, 90.7, 3), cert("Le Bourget", 149.7, 89.8, 3)], 150, 91, 3, False)
    assert hit is None and "Vimines" in why


def test_class_is_the_worse_of_the_two():
    assert dpe_letter(240, 52) == "E" and dpe_letter(334, 52) == "F" and dpe_letter(91, 3) == "B"


def test_construction_year_confirms_or_rejects():
    c = {**cert("3 Rue des Sports", 135.7, 332.7, 52), "annee_construction": 1940}
    assert choose([c], 135, 334, 52, False, 1940)[1] == "address" and choose([c], 135, 334, 52, False, 2005)[0] is None


def test_streets_named_in_the_ad():
    assert streets("Rue du Bois de Candie, au centre du village")[0].startswith("rue du bois de candie")
    assert not streets("À proximité immédiate de la rue de Boigne")
    assert not streets("Belle maison. Etude notariale Laudet, 45 faubourg Reclus CHAMBERY")
    assert same_street("649 Faubourg mache 73000 Chambéry", streets("SECTEUR FAUBOURG MACHE PROCHE CENTRE VILLE"))
    assert not same_street("12 Rue des Bois 73000 Chambéry", ["rue du bois de candie"])


HOUSE = dict(surface=93, conso=278, ges=10, dpe_date=None, year=1976, land=322, geo="area", lat=45.6029, lng=5.9111)


def test_clues_settle_a_tie(monkeypatch):
    monkeypatch.setattr(register, "plots", lambda where: [((45.6027, 5.9116), 322)])
    here = {**cert("199 Rue des Ardennes 73000 Chambéry", 93.4, 278, 10), "annee_construction": 1976, "_geopoint": "45.60271,5.91162"}
    far = {**cert("62 Route du revard 73100 Aix-les-Bains", 93, 278, 10), "_geopoint": "45.69,5.92"}
    hit, status, why = settle([here, far], HOUSE)
    assert hit is here and status == "address" and why == ["construction year", "position in the ad", "plot size"]
    assert settle([far], HOUSE) is None


def test_figures_alone_never_send_a_house_to_another_town(monkeypatch):
    far = {**cert("211 Avenue du Dauphiné 38530 Pontcharra", 93, 278, 10), "numero_dpe": "x", "_geopoint": "45.43,6.01"}
    monkeypatch.setattr(register, "query", lambda qs, near=None: [far] if near else [])
    monkeypatch.setattr(register, "plots", lambda where: [])
    out = register.locate_house({**HOUSE, "year": None}, (45.56, 5.92), "73", "73065", "Chambéry")
    assert out["status"] == "none" and "Pontcharra" in out["note"]
