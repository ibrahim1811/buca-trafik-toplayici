import zlib

import numpy as np

from collector import pano
from collector.karo import KAPALI, YOK


class SahteY:
    def __init__(self):
        self.d = {}

    def belge_yaz(self, kol, anahtar, doc):
        self.d[(kol, anahtar)] = doc

    def belge_birlestir(self, kol, anahtar, doc):
        eski = self.d.setdefault((kol, anahtar), {})
        for k, v in doc.items():
            if isinstance(v, dict):
                eski.setdefault(k, {}).update(v)
            else:
                eski[k] = v

    def belge_oku(self, kol, anahtar):
        return self.d.get((kol, anahtar))


def test_kenar_hizlari_ortalar_kapali_ve_yok():
    g = np.array([40, 60, KAPALI, YOK, 30], dtype=np.uint8)
    e = np.array([0, 0, 1, 2, -1], dtype=np.int32)
    kod = pano.kenar_hizlari(g, e, 4)
    assert kod.tolist() == [50, pano.KAPALI_KOD, pano.YOK_KOD, pano.YOK_KOD]


def test_kenar_hizlari_gercek_hiz_kapaliyi_ezer():
    g = np.array([KAPALI, 20], dtype=np.uint8)
    kod = pano.kenar_hizlari(g, np.array([0, 0], dtype=np.int32), 1)
    assert kod.tolist() == [20]


def test_ozet_uzunluk_agirlikli_ve_ilce():
    kod = np.array([25, 50, pano.YOK_KOD], dtype=np.uint8)
    serbest = np.array([50, 50, 50], dtype=np.uint8)
    uz = np.array([100.0, 300.0, 50.0])
    e = np.array([38.37, 38.37, 38.37]); b = np.array([27.20, 27.20, 27.20])
    o = pano.ozet(kod, serbest, uz, e, b)
    assert o["akis"] == 87.5
    assert o["yogun_pay"] == 0.0
    assert o["ilceler"]["Buca"]["akis"] == 87.5


def test_seri_ekle_gun_degisince_sifirlar_ve_ayni_saati_gunceller():
    y = SahteY()
    pano.seri_ekle(y, "rotalar", "2026-12-11", {"a": {"t": "08:00", "s": 10}})
    pano.seri_ekle(y, "rotalar", "2026-12-11", {"a": {"t": "08:00", "s": 12}, "b": {"t": "08:00", "s": 5}})
    d = y.belge_oku(pano.KOL, "rotalar")
    assert d["seriler"]["a"] == [{"t": "08:00", "s": 12}] and "b" in d["seriler"]
    pano.seri_ekle(y, "rotalar", "2026-12-12", {"a": {"t": "07:00", "s": 9}})
    assert y.belge_oku(pano.KOL, "rotalar")["seriler"] == {"a": [{"t": "07:00", "s": 9}]}


def test_rota_noktalari_alternatif_ve_hatayi_atlar():
    k = [{"rota": "x", "ts": "2026-12-11T08:15:00+03:00", "su_an_sn": 600, "normal_sn": 540, "trafiksiz_sn": 480, "mesafe_m": 5000},
         {"rota": "x", "alternatif": 1, "ts": "2026-12-11T08:15:00+03:00", "su_an_sn": 700},
         {"rota": "y", "ts": "2026-12-11T08:15:00+03:00"}]
    assert pano.rota_noktalari(k) == {"x": {"t": "08:15", "s": 10.0, "n": 9.0, "f": 8.0, "km": 5.0}}


def test_pano_tur_belge_yazar(tmp_path, monkeypatch):
    from collector import ag as agmod
    a = agmod.kur([{"type": "node", "id": 1, "lat": 38.37, "lon": 27.20}, {"type": "node", "id": 2, "lat": 38.371, "lon": 27.201},
                   {"type": "way", "id": 9, "nodes": [1, 2], "tags": {"highway": "primary", "name": "Test Caddesi"}}])
    agmod.kaydet(a, tmp_path / "ag.npz")
    y = SahteY()
    p = pano.Pano(tmp_path, y)
    enlem, boylam = [38.3705], [27.2005]
    p.tur(np.array([30], dtype=np.uint8), enlem, boylam, "2026-12-12", "0815")
    t = y.belge_oku(pano.KOL, "t_0815")
    assert t["saat"] == "08:15" and t["kenar"] == len(a.kenar_u)
    assert np.frombuffer(zlib.decompress(t["hiz"]), dtype=np.uint8)[0] == 30
    assert y.belge_oku(pano.KOL, "durum")["turlar"]["0815"]["tarih"] == "2026-12-12"
    assert y.belge_oku(pano.KOL, "serbest")["kaynak"] == "OSM hız sınırı tahmini"


def test_donmus_otobus_15_dk_sonra_elenir():
    s = pano.DonmusSuzgec(esik_sn=900)
    assert s.hareketli_mi(1, 38.4, 27.1, 0)
    assert s.hareketli_mi(1, 38.4, 27.1, 600)
    assert not s.hareketli_mi(1, 38.4, 27.1, 1000)
    assert s.hareketli_mi(1, 38.41, 27.1, 1100)
    tur = {"hatlar": {"285": {"t": 1500, "o": [[1, 38.41, 27.1, 0], [2, 38.3, 27.0, 1]]}}}
    assert [o["h"] for o in pano.otobus_belgesi(tur, "x", s)["otobusler"]] == ["285", "285"]
