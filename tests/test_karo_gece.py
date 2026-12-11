import sys

import numpy as np

import karo_gece
from collector import ag, karo
from tests.test_ag import OGELER


class SahteY:
    def __init__(self, cfg=None):
        self.yazilan = {}

    def gun_tomtom_oku(self, tarih):
        return [{"rota": "yer_git", "alternatif": 0, "ts": "2026-12-11T08:05:00+03:00", "su_an_sn": 60}]

    def belge_yaz(self, kol, id_, doc):
        self.yazilan[(kol, id_)] = doc


def _hazirla(tmp_path, monkeypatch):
    k = karo.HucreKaydi()
    k.ekle_veya_bul("1:1:1:1", 38.38, 27.17, "Local road")
    k.ekle_veya_bul("1:1:1:2", 38.38, 27.18, "Local road")
    k.ekle_veya_bul("1:1:1:3", 38.00002, 27.0005, "Local road")
    yuklenen = []

    def indir(tag, desen, hedef, repo=None):
        hedef.mkdir(parents=True, exist_ok=True)
        if tag == "karo-hucreler":
            k.kaydet(hedef / "hucreler.npz")
        elif tag == "ag-v1":
            ag.kaydet(ag.kur(OGELER), hedef / "ag.npz")
        elif tag == "hiz-guncel":
            return False
        else:
            with open(hedef / "0800.npz", "wb") as f:
                np.savez_compressed(f, t0800=np.array([20, 40, 25], dtype=np.uint8), t0815=np.array([30, 40], dtype=np.uint8))
        return True

    y = SahteY()
    monkeypatch.setattr(karo_gece.arsiv, "indir", indir)
    monkeypatch.setattr(karo_gece.arsiv, "yukle", lambda tag, dosyalar, repo=None: yuklenen.append((tag, [p.name for p in dosyalar])))
    monkeypatch.setattr(karo_gece, "ayarlar", lambda: {"saat_dilimi": "Europe/Istanbul",
                                                         "konumlar": {"ev": {"enlem": 38.0, "boylam": 27.0}},
                                                         "yerler": [{"id": "yer", "enlem": 38.0, "boylam": 27.002}]})
    monkeypatch.setattr(karo_gece, "Yukleyici", lambda c: y)
    monkeypatch.setattr(karo_gece, "KLASOR", tmp_path)
    monkeypatch.setattr(sys, "argv", ["karo_gece.py", "--tarih", "2026-12-11"])
    return y, yuklenen


def test_gece_ilce(tmp_path, monkeypatch):
    y, yuklenen = _hazirla(tmp_path, monkeypatch)
    assert karo_gece.main() == 0
    doc = y.yazilan[("trafik_ilce", "2026-12-11")]
    assert set(doc["ilceler"]["Buca"]) == {"08:00", "08:15"}
    assert ("karo-hucreler", ["serbest.npz"]) in yuklenen


def test_gece_ikinci_kez_serbest_degismez(tmp_path, monkeypatch):
    y, yuklenen = _hazirla(tmp_path, monkeypatch)
    karo_gece.main()
    once = np.load(tmp_path / "serbest.npz")["serbest"].copy()
    karo_gece.main()
    assert np.array_equal(np.load(tmp_path / "serbest.npz")["serbest"], once)


def test_gece_hiz_tablosu(tmp_path, monkeypatch):
    y, yuklenen = _hazirla(tmp_path, monkeypatch)
    karo_gece.main()
    doc = y.yazilan[("trafik_hiz", "5_0")]
    assert doc["toplam"] == 1 and doc["kenar_sayisi"] == 4 and isinstance(doc["veri"], bytes)
    assert ("hiz-guncel", ["tablo.npz"]) in yuklenen
    with np.load(tmp_path / "tablo.npz") as d:
        assert d["tablo"][:, 4, 4].max() == 25 and "2026-12-11" in d["tarihler"].tolist()


def test_gece_kalibrasyon(tmp_path, monkeypatch):
    y, yuklenen = _hazirla(tmp_path, monkeypatch)
    karo_gece.main()
    with np.load(tmp_path / "katsayi.npz") as d:
        assert d["katsayi"][6] > 1.0 and d["tarih"] == "2026-12-11"
    assert ("hiz-guncel", ["katsayi.npz"]) in yuklenen
