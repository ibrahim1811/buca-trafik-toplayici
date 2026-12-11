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
    yol = tmp_path / "h.npz"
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


class SahteDepo:
    def __init__(self, sayi=0):
        self.sayi, self.eklenen = sayi, []

    def karo_oku(self, gun):
        return self.sayi

    def karo_artir(self, gun, n):
        self.eklenen.append(n)


def _oturum(tmp_path, monkeypatch, depo, limit=45000, hucre_var=True):
    yuklenen = []
    monkeypatch.setattr(karo.arsiv, "indir", lambda tag, desen, hedef, repo=None: hucre_var)
    monkeypatch.setattr(karo.arsiv, "yukle", lambda tag, dosyalar, repo=None: yuklenen.append((tag, [p.name for p in dosyalar])))
    monkeypatch.setattr(karo, "karolar", lambda *a: [(4714, 3148), (1, 1), (2, 2)])
    monkeypatch.setattr(karo, "indir", lambda xy, fn, anahtar, paralel=8: {(4714, 3148): PBF, (1, 1): b"", (2, 2): None})
    o = karo.KaroOturumu(tmp_path, depo, limit=limit)
    return o, yuklenen


def test_oturum_tur_ve_bitir(tmp_path, monkeypatch):
    depo = SahteDepo()
    o, yuklenen = _oturum(tmp_path, monkeypatch, depo, hucre_var=False)
    assert o.baslat("2026-12-11")
    assert o.tur("0915", "k") == 3
    assert o.bos == {(1, 1)} and depo.eklenen == [3]
    o.bitir("2026-12-11")
    assert yuklenen[0] == ("karo-hucreler", ["hucreler.npz", "bos.json"])
    assert yuklenen[1] == ("karo-2026-12-11", ["0915.npz"])
    g = np.load(tmp_path / "0915.npz")["t0915"]
    assert len(g) == len(o.kayit) and (g != 255).sum() > 500


def test_oturum_limit(tmp_path, monkeypatch):
    o, _ = _oturum(tmp_path, monkeypatch, SahteDepo(44999))
    o.baslat("2026-12-11")
    assert o.tur("0915", "k") == 0


def test_oturum_arsiv_hatasi_kapatir(tmp_path, monkeypatch):
    o, _ = _oturum(tmp_path, monkeypatch, SahteDepo())

    def hata(*a, **k):
        raise karo.arsiv.ArsivHatasi("ağ")
    monkeypatch.setattr(karo.arsiv, "indir", hata)
    assert not o.baslat("2026-12-11") and o.tur("0915", "k") == 0


def test_kayit_kaybolursa_karo_kapanir(tmp_path, monkeypatch):
    o, _ = _oturum(tmp_path, monkeypatch, SahteDepo())

    def indir(tag, desen, hedef, repo=None):
        (hedef / "bos.json").write_text("[]", encoding="utf-8")
        return True
    monkeypatch.setattr(karo.arsiv, "indir", indir)
    assert not o.baslat("2026-12-11")


def test_yedek_kayit_kullanilir(tmp_path):
    k = karo.HucreKaydi()
    k.ekle_veya_bul("1:2:3:4", 38.0, 27.0, "x")
    k.kaydet(tmp_path / "hucreler_yedek.npz")
    assert len(karo.HucreKaydi.yukle_klasor(tmp_path)) == 1


def test_bitir_iki_kopya(tmp_path, monkeypatch):
    o, yuklenen = _oturum(tmp_path, monkeypatch, SahteDepo(), hucre_var=False)
    o.baslat("2026-12-11")
    o.tur("0915", "k")
    o.bitir("2026-12-11")
    assert [y for y in yuklenen if y[0] == "karo-hucreler"] == [("karo-hucreler", ["hucreler.npz", "bos.json"]), ("karo-hucreler", ["hucreler_yedek.npz"])]


def test_bozuk_karo_turu_bozmaz(tmp_path, monkeypatch):
    o, _ = _oturum(tmp_path, monkeypatch, SahteDepo(), hucre_var=False)
    monkeypatch.setattr(karo, "indir", lambda xy, fn, anahtar, paralel=8: {(4714, 3148): PBF, (1, 1): b"\xff\x00bozuk"})
    o.baslat("2026-12-11")
    assert o.tur("0915", "k") == 3 and (1, 1) not in o.bos


def test_yok_sonraki_gercek_hizla_ezilir(monkeypatch):
    import mapbox_vector_tile
    katman = {"Traffic flow": {"extent": 4096, "features": [
        {"properties": {"road_type": "x"}, "geometry": {"type": "LineString", "coordinates": [[100, 100], [110, 100]]}},
        {"properties": {"road_type": "y", "traffic_level": 40}, "geometry": {"type": "LineString", "coordinates": [[100, 100], [110, 100]]}}]}}
    monkeypatch.setattr(mapbox_vector_tile, "decode", lambda b: katman)
    o = karo.ornekle(b"x", 1, 1)
    assert o and all(h == 40 for _, h, *_ in o)


def test_yedek_hatasi_goruntuyu_engellemez(tmp_path, monkeypatch):
    o, yuklenen = _oturum(tmp_path, monkeypatch, SahteDepo(), hucre_var=False)
    o.baslat("2026-12-11")
    o.tur("0915", "k")

    def yukle(tag, dosyalar, repo=None):
        if dosyalar[0].name == "hucreler_yedek.npz":
            raise karo.arsiv.ArsivHatasi("ağ")
        yuklenen.append((tag, [p.name for p in dosyalar]))
    monkeypatch.setattr(karo.arsiv, "yukle", yukle)
    o.bitir("2026-12-11")
    assert ("karo-2026-12-11", ["0915.npz"]) in yuklenen


def test_bitir_disk_hatasi_cokertmez(tmp_path, monkeypatch):
    o, _ = _oturum(tmp_path, monkeypatch, SahteDepo(), hucre_var=False)
    o.baslat("2026-12-11")
    o.tur("0915", "k")
    monkeypatch.setattr(karo.HucreKaydi, "kaydet", lambda self, yol: (_ for _ in ()).throw(OSError("disk dolu")))
    o.bitir("2026-12-11")
