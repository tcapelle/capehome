from capehome.parse import dpe_letter
from capehome.register import choose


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
