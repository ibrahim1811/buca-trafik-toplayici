import numpy as np
from pathlib import Path

from collector import karo

PBF = (Path(__file__).parent / "veri" / "buca_z13.pbf").read_bytes()
BBOX = (38.05, 38.75, 26.70, 27.55)


def test_karolar_bbox():
    k = karo.karolar(BBOX, 13)
    assert (4714, 3148) in k
    assert 300 < len(k) < 480


def test_ornekle_buca():
    o = karo.ornekle(PBF, 4714, 3148, 13)
    assert len(o) > 500
    anahtar, hiz, tip, enlem, boylam = o[0]
    assert anahtar.startswith("4714:3148:")
    assert 0 <= hiz <= 254 and 38.35 < enlem < 38.43 and 27.15 < boylam < 27.22
    assert len({a for a, *_ in o}) == len(o)


def test_bos_karo():
    assert karo.ornekle(b"", 1, 1, 13) == []
    assert karo.ornekle(None, 1, 1, 13) == []


def test_hucre_kaydi_ekleme(tmp_path):
    k = karo.HucreKaydi()
    a = k.ekle_veya_bul("1:2:3:4", 38.0, 27.0, "Local road")
    b = k.ekle_veya_bul("1:2:3:5", 38.1, 27.1, "Local road")
    assert (a, b) == (0, 1) and k.ekle_veya_bul("1:2:3:4", 0, 0, "") == 0
    yol = tmp_path / "h.json"
    k.kaydet(yol)
    k2 = karo.HucreKaydi.yukle(yol)
    assert k2.ekle_veya_bul("1:2:3:5", 0, 0, "") == 1 and k2.ekle_veya_bul("9:9:9:9", 1, 1, "x") == 2


def test_goruntu():
    k = karo.HucreKaydi()
    k.ekle_veya_bul("eski:0:0:0", 1, 1, "x")
    g = karo.goruntu([("a:1:1:1", 40, "x", 1, 1), ("a:1:1:2", 254, "x", 1, 1)], k)
    assert g.dtype == np.uint8 and list(g) == [255, 40, 254]


def test_indir_sayar(monkeypatch):
    cagri = []

    class Y:
        def __init__(self, kod):
            self.status_code, self.content = kod, b"x" if kod == 200 else b""

    monkeypatch.setattr(karo.requests, "get", lambda url, params, timeout: Y(200 if "/1/1" in url else 404))
    sonuc = karo.indir([(1, 1), (2, 2)], lambda: cagri.append(1) or True, anahtar="k", paralel=2)
    assert sonuc[(1, 1)] == b"x" and sonuc[(2, 2)] is None and len(cagri) == 2
