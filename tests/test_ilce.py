import numpy as np

from collector import ilce


def test_doldur():
    assert list(ilce.doldur(np.array([5, 6], dtype=np.uint8), 4)) == [5, 6, 255, 255]


def test_serbest_ilk_ve_kayan():
    g = [np.array([10, 255, 254], dtype=np.uint8), np.array([50, 255, 254], dtype=np.uint8)]
    s = ilce.serbest_guncelle(None, g, 3)
    assert s[0] > 40 and s[1] == 0 and s[2] == 0
    s2 = ilce.serbest_guncelle(np.array([100, 30, 0], dtype=np.float32), [np.array([50, 255, 254], dtype=np.uint8)], 3)
    assert abs(s2[0] - 90) < 1e-3 and s2[1] == 30


def test_ozet():
    enlem = np.array([38.38, 38.38, 38.46])
    boylam = np.array([27.17, 27.18, 27.11])
    serbest = np.array([50, 50, 40], dtype=np.float32)
    g = {"0800": np.array([25, 50, 40], dtype=np.uint8), "0815": np.array([255, 255], dtype=np.uint8)}
    o = ilce.ozet(g, serbest, enlem, boylam)
    assert o["Buca"]["08:00"] == {"hiz": 37.5, "oran": 0.75, "n": 2}
    assert "08:15" not in o.get("Buca", {})
    assert o["Karşıyaka"]["08:00"]["oran"] == 1.0
