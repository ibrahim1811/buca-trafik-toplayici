from collector import config as C
from collector import yerler


def cfg():
    c = {k: v for k, v in C.VARSAYILAN.items()}
    c["konumlar"] = {"ev": {"enlem": 38.3969, "boylam": 27.2003}}
    return c


def test_araba_rotalari():
    r = yerler.araba_rotalari(cfg())
    assert len(r) == 8
    s = next(x for x in r if x["id"] == "sirinyer_git")
    assert s["a"]["enlem"] == 38.3969 and s["b"]["enlem"] == 38.3905
    assert s["hedef"] == "sirinyer" and s["yon"] == "git"
    d = next(x for x in r if x["id"] == "tinaztepe_don")
    assert d["a"]["enlem"] == 38.3685 and d["b"]["enlem"] == 38.3969
    assert not any(x["hedef"] == "evka1_pazar" for x in r)


def test_yer_duraklari():
    h = yerler.yer(cfg(), "hasanaga")
    assert h["duraklar_don"] == [40739] and h["duraklar_git"] == [40740, 40742]
    assert yerler.yer(cfg(), "radikal")["duraklar_git"] == [40012, 40014]


def test_config_degerleri():
    assert C.VARSAYILAN["tomtom_aralik_dk"] == 15 and C.VARSAYILAN["otobus_aralik_dk"] == 20
    assert "304" in C.VARSAYILAN["hatlar"]
