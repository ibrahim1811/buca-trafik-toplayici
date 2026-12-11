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


def test_tur_birakildi_ucuncude_durdurur(cfg, monkeypatch):
    saat = {"t": 0.0}
    monkeypatch.setattr(tomtom.time, "monotonic", lambda: saat["t"])
    depo = SahteDepo()
    s = tomtom.Sayac(cfg, depo)
    for _ in range(2):
        s.tur_birakildi()
        saat["t"] += 1000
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


def test_ayni_patlama_tek_birakma(cfg, monkeypatch):
    saat = {"t": 100.0}
    monkeypatch.setattr(tomtom.time, "monotonic", lambda: saat["t"])
    s = tomtom.Sayac(cfg, SahteDepo())
    s.tur_birakildi()
    saat["t"] += 30
    s.tur_birakildi()
    assert s.durum()["birakilan"] == 1
    saat["t"] += 600
    s.tur_birakildi()
    assert s.durum()["birakilan"] == 2


class Belge:
    def __init__(self, db, ad):
        self.db, self.ad = db, ad

    def get(self, **kw):
        self.db.get_kw.append(kw)
        v = self.db.veri.get(self.ad)
        return type("S", (), {"to_dict": lambda _s: dict(v) if v else None})()

    def set(self, alanlar, merge=False):
        self.db.veri.setdefault(self.ad, {}).update(alanlar)


class Toplu:
    def __init__(self, db):
        self.db, self.islemler = db, []

    def set(self, belge, alanlar, merge=False):
        self.islemler.append((belge, alanlar))

    def commit(self, **kw):
        if self.db.patla:
            raise RuntimeError("commit")
        self.db.commitler += 1
        for b, a in self.islemler:
            for k, v in a.items():
                eski = self.db.veri.setdefault(b.ad, {}).get(k, 0)
                self.db.veri[b.ad][k] = eski + 1 if v.__class__.__name__ == "Increment" else v


class SahteDb:
    def __init__(self, patla=False):
        self.veri, self.get_kw, self.commitler, self.patla = {}, [], 0, patla

    def collection(self, ad):
        return type("K", (), {"document": lambda _k, ad2: Belge(self, ad2)})()

    def batch(self):
        return Toplu(self)


def test_firestore_artir_tek_commit():
    from collector.firestore import FirestoreSayacDeposu
    db = SahteDb()
    d = FirestoreSayacDeposu(db)
    d.artir("2026-12-11", "2026-12")
    assert db.commitler == 1
    assert db.veri["2026-12-11"]["gunluk"] == 1 and db.veri["2026-12"]["aylik"] == 1


def test_firestore_oku_zaman_asimli():
    from collector.firestore import FirestoreSayacDeposu
    db = SahteDb()
    FirestoreSayacDeposu(db).oku("2026-12-11", "2026-12")
    assert db.get_kw and all(kw.get("timeout") for kw in db.get_kw)
