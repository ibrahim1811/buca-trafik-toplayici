import pytest

import nasil

CFG = {"konumlar": {"ev": {"enlem": 38.39, "boylam": 27.2}}, "yerler": [{"id": "sirinyer", "enlem": 38.3905, "boylam": 27.1483}]}


def test_yer_coz():
    assert nasil.yer_coz(CFG, "ev") == (38.39, 27.2)
    assert nasil.yer_coz(CFG, "Sirinyer") == (38.3905, 27.1483)
    assert nasil.yer_coz(CFG, "38.41, 27.13") == (38.41, 27.13)


def test_yer_coz_adres(monkeypatch):
    monkeypatch.setattr(nasil, "_adres", lambda cfg, m: {"enlem": 38.45, "boylam": 27.21, "bulunan_adres": "x"})
    assert nasil.yer_coz(CFG, "Bornova Metro") == (38.45, 27.21)
    monkeypatch.setattr(nasil, "_adres", lambda cfg, m: None)
    with pytest.raises(ValueError):
        nasil.yer_coz(CFG, "olmayan yer")


def test_farkli_rotalar():
    r = [{"amac": "hizli", "kenarlar": [1, 2]}, {"amac": "kisa", "kenarlar": [1, 2]}, {"amac": "az_trafik", "kenarlar": [3]}]
    assert [x["amac"] for x in nasil.farkli(r)] == ["hizli", "az_trafik"]
