import numpy as np

from collector import ag

DUGUMLER = {1: (38.000, 27.000), 2: (38.000, 27.001), 3: (38.000, 27.002), 4: (38.001, 27.001), 5: (37.999, 27.001)}
OGELER = [{"type": "node", "id": i, "lat": a, "lon": b} for i, (a, b) in DUGUMLER.items()] + [
    {"type": "way", "id": 10, "nodes": [1, 2, 3], "tags": {"highway": "residential", "name": "A Sokak"}},
    {"type": "way", "id": 11, "nodes": [4, 2, 5], "tags": {"highway": "primary", "name": "B Caddesi", "oneway": "yes", "maxspeed": "50"}},
    {"type": "way", "id": 12, "nodes": [3, 1], "tags": {"highway": "footway"}},
]


def _dugum(a, osm_id):
    return int(np.where(a.dugum_osm == osm_id)[0][0])


def test_kur_bolme():
    a = ag.kur(OGELER)
    assert len(a.kenar_u) == 4 and len(a.dugum_enlem) == 5
    assert sorted(a.adlar[i] for i in a.ad) == ["A Sokak", "A Sokak", "B Caddesi", "B Caddesi"]
    assert 80 < a.uzunluk.min() < 95


def test_yonlu_ve_hiz():
    a = ag.kur(OGELER)
    ofs, hedef, kenar = a.csr()
    komsu = lambda d: {int(x) for x in hedef[ofs[d]:ofs[d + 1]]}
    assert _dugum(a, 2) in komsu(_dugum(a, 4))
    assert _dugum(a, 4) not in komsu(_dugum(a, 2))
    assert _dugum(a, 1) in komsu(_dugum(a, 2))
    b = [i for i in range(4) if a.adlar[a.ad[i]] == "B Caddesi"]
    assert all(a.maxspeed[i] == 50 for i in b)
    assert all(a.maxspeed[i] == ag.VARSAYILAN_HIZ[ag.SINIF["residential"]] for i in range(4) if i not in b)


def test_noktalar():
    a = ag.kur(OGELER)
    assert np.bincount(a.nokta_kenar, minlength=4).min() >= 9


def test_ters_tek_yon():
    o = OGELER[:5] + [{"type": "way", "id": 13, "nodes": [1, 2], "tags": {"highway": "tertiary", "oneway": "-1"}}]
    a = ag.kur(o)
    ofs, hedef, _ = a.csr()
    d1, d2 = _dugum(a, 1), _dugum(a, 2)
    assert d1 in set(hedef[ofs[d2]:ofs[d2 + 1]].tolist()) and d2 not in set(hedef[ofs[d1]:ofs[d1 + 1]].tolist())


def test_kaydet_yukle(tmp_path):
    a = ag.kur(OGELER)
    ag.kaydet(a, tmp_path / "ag.npz")
    b = ag.yukle(tmp_path / "ag.npz")
    assert b.adlar == a.adlar and np.array_equal(b.kenar_u, a.kenar_u) and np.array_equal(b.tek_yon, a.tek_yon)
