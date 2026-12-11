from datetime import date, datetime
from zoneinfo import ZoneInfo

import numpy as np

from collector import ag, hiz, yonlendirme as Y

TZ = ZoneInfo("Europe/Istanbul")
D = {1: (38.000, 27.000), 2: (38.000, 27.001), 3: (38.000, 27.002), 4: (38.001, 27.000), 5: (38.001, 27.002),
     6: (38.010, 27.010), 7: (38.010, 27.011)}
OGELER = [{"type": "node", "id": i, "lat": a, "lon": b} for i, (a, b) in D.items()] + [
    {"type": "way", "id": 10, "nodes": [1, 2, 3], "tags": {"highway": "residential", "name": "Kısa Sk"}},
    {"type": "way", "id": 11, "nodes": [1, 4, 5, 3], "tags": {"highway": "primary", "name": "Uzun Cd"}},
    {"type": "way", "id": 12, "nodes": [6, 7], "tags": {"highway": "residential", "name": "Ada Sk"}},
]
S, T, ADA = D[1], D[3], D[7]
CUMA_08 = datetime(2026, 12, 11, 8, 0, tzinfo=TZ)


def _kur(kisa_hiz=5):
    a = ag.kur(OGELER)
    tablo = np.zeros((len(a.kenar_u), 7, hiz.DILIM), dtype=np.uint8)
    for k in range(len(a.kenar_u)):
        if a.adlar[a.ad[k]] == "Kısa Sk":
            tablo[k, :, :] = kisa_hiz
    return a, tablo


def test_hizli_ve_kisa():
    a, tablo = _kur()
    h = Y.rota(a, tablo, S, T, CUMA_08, "hizli")
    k = Y.rota(a, tablo, S, T, CUMA_08, "kisa")
    assert h["etiket"] == "Uzun Cd" and k["etiket"] == "Kısa Sk"
    assert h["sure_sn"] < k["sure_sn"] and k["mesafe_m"] < h["mesafe_m"]
    assert 380 < h["mesafe_m"] < 410


def test_az_trafik():
    a, tablo = _kur(kisa_hiz=40)
    for k in range(len(a.kenar_u)):
        if a.adlar[a.ad[k]] == "Kısa Sk":
            tablo[k, 4, hiz.dilim("0800")] = 8
    assert Y.rota(a, tablo, S, T, CUMA_08, "az_trafik")["etiket"] == "Uzun Cd"


def test_zaman_bagimli():
    a, tablo = _kur(kisa_hiz=40)
    for k in range(len(a.kenar_u)):
        if a.adlar[a.ad[k]] == "Kısa Sk":
            tablo[k, 4, hiz.dilim("0800")] = 4
    sabah = Y.rota(a, tablo, S, T, CUMA_08, "hizli")
    ogle = Y.rota(a, tablo, S, T, CUMA_08.replace(hour=13), "hizli")
    assert sabah["etiket"] == "Uzun Cd" and ogle["etiket"] == "Kısa Sk"


def test_ulasilamaz():
    a, tablo = _kur()
    assert Y.rota(a, tablo, S, ADA, CUMA_08) is None


def test_en_iyi_cikis():
    a, tablo = _kur(kisa_hiz=40)
    for k in range(len(a.kenar_u)):
        if a.adlar[a.ad[k]] == "Kısa Sk":
            tablo[k, 4, :] = 4
            tablo[k, 4, hiz.dilim("1400")] = 60
    e = Y.en_iyi_cikis(a, tablo, S, T, date(2026, 12, 11))
    assert len(e["en_iyi"]) == 3 and e["en_iyi"][0]["saat"] == "14:00"
    assert len(e["dilimler"]) == hiz.DILIM


def test_sinif_suresi_ve_katsayi():
    a, tablo = _kur(kisa_hiz=40)
    r = Y.rota(a, tablo, S, T, CUMA_08, "kisa")
    assert abs(sum(r["sinif_sn"]) - r["sure_sn"]) <= 1 and r["sinif_sn"][6] > 0
    k = np.ones(8, dtype=np.float32)
    k[6] = 2.0
    r2 = Y.rota(a, tablo, S, T, CUMA_08, "kisa", katsayi=k)
    assert abs(r2["sure_sn"] - 2 * r["sure_sn"]) <= 1


def test_sezgisel_kabul_edilebilir_hiz():
    a, tablo = _kur(kisa_hiz=200)
    k = np.full(8, 0.5, dtype=np.float32)
    o = Y.onbellek(a, tablo, k)
    assert o.vmax_ms >= 200 / 0.5 / 3.6
