import zlib

import numpy as np

from collector import ag, hiz
from tests.test_ag import OGELER


def _ag():
    return ag.kur(OGELER)


def test_dilim():
    assert hiz.dilim("0600") == 0 and hiz.dilim("0745") == 3 and hiz.dilim("2345") == 35 and hiz.dilim("0300") is None


def test_eslestir():
    a = _ag()
    e = hiz.eslestir(a, np.array([38.00002, 38.01]), np.array([27.0005, 27.0005]))
    assert a.adlar[a.ad[e[0]]] == "A Sokak" and e[1] == -1


def test_tablo_guncelle():
    a = _ag()
    tablo = np.zeros((len(a.kenar_u), 7, hiz.DILIM), dtype=np.uint8)
    eslesme = np.array([0, 0, 1, -1], dtype=np.int32)
    g = {"0800": np.array([20, 40, 50, 99], dtype=np.uint8), "0815": np.array([30, 254], dtype=np.uint8)}
    hiz.tablo_guncelle(tablo, 2, g, eslesme)
    d = hiz.dilim("0800")
    assert tablo[0, 2, d] == 30 and tablo[1, 2, d] == 50 and tablo[2, 2, d] == 0
    hiz.tablo_guncelle(tablo, 2, {"0800": np.array([70, 70], dtype=np.uint8)}, eslesme)
    assert tablo[0, 2, d] == 40


def test_veri_yok_maxspeed():
    a = _ag()
    tablo = np.zeros((len(a.kenar_u), 7, hiz.DILIM), dtype=np.uint8)
    tablo[0, 1, 5] = 33
    h = hiz.hiz_dizisi(tablo, a, 1, 5)
    assert h[0] == 33
    assert h[1] == a.maxspeed[1] * hiz.SINIF_KATSAYI[int(a.sinif[1])]
    assert hiz.hiz_dizisi(tablo, a, 1, 9)[0] == 33
    assert hiz.hiz_dizisi(tablo, a, 4, 9)[0] == 33


def test_parcalar():
    tablo = np.random.default_rng(1).integers(0, 250, (60000, 7, hiz.DILIM), dtype=np.uint8)
    p = hiz.parcalar(tablo, 3, boyut=500_000)
    assert len(p) > 1 and all(len(x) <= 500_000 for x in p)
    geri = np.frombuffer(zlib.decompress(b"".join(p)), dtype=np.uint8).reshape(60000, hiz.DILIM)
    assert np.array_equal(geri, tablo[:, 3, :])


def test_kalibrasyon():
    s = [0.0] * 8
    a, b = list(s), list(s)
    a[2], b[6] = 100.0, 100.0
    k = hiz.kalibrasyon([(1.5, a), (0.8, b)], None)
    assert abs(k[2] - 1.5) < 1e-6 and abs(k[6] - 0.8) < 1e-6 and abs(k[0] - 1.15) < 1e-6
    k2 = hiz.kalibrasyon([(2.0, a)], np.ones(8, dtype=np.float32))
    assert abs(k2[2] - 1.2) < 1e-6 and abs(k2[0] - 1.2) < 1e-6
    assert np.array_equal(hiz.kalibrasyon([], None), np.ones(8, dtype=np.float32))
