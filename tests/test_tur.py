from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import bulut
from collector import http, otobus, tomtom


class Sayac:
    def __init__(self):
        self.birakma = 0

    def tur_birakildi(self):
        self.birakma += 1


def hatlar(n):
    return [{"id": f"h{i}_gidis", "hat": f"h{i}", "yon": "gidis"} for i in range(n)]


def test_tur_limitte_kesilir(monkeypatch):
    cagri = []

    def sorgula(sayac, hy):
        cagri.append(hy["id"])
        if len(cagri) == 2:
            raise http.LimitHatasi("HTTP 429")
        return {}, []

    monkeypatch.setattr(otobus, "sorgula", sorgula)
    monkeypatch.setattr(otobus, "kayit", lambda hy, *a, **k: {"id": hy["id"], "otobus": {}})
    s = Sayac()
    kayitlar = otobus.tur({"esikler": {}}, s, hatlar(4), datetime(2026, 12, 11, 12, tzinfo=ZoneInfo("Europe/Istanbul")))
    assert len(cagri) == 2
    assert [k.get("hata") for k in kayitlar] == [None, "limit", "limit", "limit"]
    assert s.birakma == 1


def test_tomtom_turu_limitte_kesilir(monkeypatch):
    cagri = []

    def rota_sorgula(sayac, a, b):
        cagri.append(1)
        raise http.LimitHatasi("HTTP 429")

    monkeypatch.setattr(tomtom, "rota_sorgula", rota_sorgula)
    cfg = {
        "konumlar": {"x": {"enlem": 1, "boylam": 1}, "y": {"enlem": 2, "boylam": 2}},
        "rotalar": [{"id": "xy", "baslangic": "x", "bitis": "y"}, {"id": "yx", "baslangic": "y", "bitis": "x"}],
        "esikler": {},
    }
    s = Sayac()
    kayitlar = bulut.tomtom_turu(cfg, s, "ts")
    assert len(cagri) == 1
    assert [k["hata"] for k in kayitlar] == ["limit", "limit"]
    assert s.birakma == 1


def test_gece_istek_yok(monkeypatch):
    tz = ZoneInfo("Europe/Istanbul")
    an = datetime(2026, 12, 11, 2, 0, tzinfo=tz)
    uykular = []
    monkeypatch.setattr(bulut, "ayarlar", lambda: {"tomtom_aralik_dk": 10, "otobus_aralik_dk": 15, "eshot_aralik_dk": 1})
    monkeypatch.setattr(bulut, "calisma_saatinde", lambda an, cfg: False)
    monkeypatch.setattr(bulut.C, "simdi", lambda cfg: an + timedelta(seconds=sum(uykular)))
    monkeypatch.setattr(bulut.C, "klasorleri_olustur", lambda: None)
    monkeypatch.setattr(bulut.time, "sleep", uykular.append)

    def yasak(*a, **k):
        raise AssertionError("gece dış çağrı yapıldı")

    for ad in ("Yukleyici", "statik_kontrol", "tomtom_turu"):
        monkeypatch.setattr(bulut, ad, yasak)
    monkeypatch.setattr(bulut.eshot, "statik_indir", yasak)
    monkeypatch.setattr(bulut.otobus, "hazirla", yasak)
    monkeypatch.setattr(bulut.sys, "argv", ["bulut.py"])
    assert bulut.main() == 0
    assert sum(uykular) > 20 * 60


def test_koordinatsiz_rota_limit_sayilmaz(monkeypatch):
    def rota_sorgula(sayac, a, b):
        raise http.LimitHatasi("HTTP 429")

    monkeypatch.setattr(tomtom, "rota_sorgula", rota_sorgula)
    cfg = {
        "konumlar": {"x": {"enlem": 1, "boylam": 1}, "y": {"enlem": 2, "boylam": 2}, "z": {"enlem": None}},
        "rotalar": [{"id": "xy", "baslangic": "x", "bitis": "y"}, {"id": "xz", "baslangic": "x", "bitis": "z"}],
        "esikler": {},
    }
    kayitlar = bulut.tomtom_turu(cfg, Sayac(), "ts")
    assert [k["rota"] for k in kayitlar] == ["xy"]
