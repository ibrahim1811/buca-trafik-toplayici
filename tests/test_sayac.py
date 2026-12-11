import pytest

from collector import config as C
from collector import tomtom


class SahteDepo:
    def __init__(self, veri=None, patla=False):
        self.veri = veri or {"gunluk": 0, "aylik": 0, "birakilan": 0, "durdurulan": False}
        self.artirmalar = 0
        self.yazilan = []
        self.patla = patla

    def oku(self, gun, ay):
        if self.patla:
            raise RuntimeError("firestore yok")
        return dict(self.veri)

    def artir(self, gun, ay):
        if self.patla:
            raise RuntimeError("firestore yok")
        self.artirmalar += 1

    def yaz(self, gun, alanlar):
        if self.patla:
            raise RuntimeError("firestore yok")
        self.yazilan.append(alanlar)


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "SAYAC_YOLU", tmp_path / "sayac.json")
    return {"saat_dilimi": "Europe/Istanbul", "tomtom_gunluk_limit": 2000, "tomtom_aylik_limit": None}


def test_init_depodan_yukler(cfg):
    s = tomtom.Sayac(cfg, SahteDepo({"gunluk": 120, "aylik": 900, "birakilan": 1, "durdurulan": False}))
    d = s.durum()
    assert d["gunluk"] == 120 and d["aylik"] == 900 and d["birakilan"] == 1


def test_artir_depoya_yazar(cfg):
    depo = SahteDepo()
    s = tomtom.Sayac(cfg, depo)
    s.artir()
    s.artir()
    assert depo.artirmalar == 2
    assert s.durum()["gunluk"] == 2


def test_durdurulan_depodan_gelir(cfg):
    s = tomtom.Sayac(cfg, SahteDepo({"gunluk": 5, "aylik": 5, "birakilan": 3, "durdurulan": True}))
    izin, _ = s.izin_var_mi()
    assert izin is False


def test_tur_birakildi_ucuncude_durdurur(cfg):
    depo = SahteDepo()
    s = tomtom.Sayac(cfg, depo)
    s.tur_birakildi()
    s.tur_birakildi()
    assert s.izin_var_mi()[0] is True
    s.tur_birakildi()
    assert s.izin_var_mi()[0] is False
    assert {"durdurulan": True} in [{k: v for k, v in y.items() if k == "durdurulan"} for y in depo.yazilan]


def test_depo_hatasi_yerele_duser(cfg):
    s = tomtom.Sayac(cfg, SahteDepo(patla=True))
    s.artir()
    s.tur_birakildi()
    assert s.durum()["gunluk"] == 1
    assert C.SAYAC_YOLU.exists()
