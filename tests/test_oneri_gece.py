import sys

import oneri_gece
from collector import otobus, profil

YERLER = [{"id": "sirinyer", "enlem": 38.3905, "boylam": 27.1483, "araba": True, "duraklar_git": [3], "duraklar_don": [3]},
          {"id": "evka1_pazar", "enlem": 38.3992, "boylam": 27.1979, "araba": False, "duraklar_git": [2], "duraklar_don": [2]}]
HAZIR = [{"id": "875_gidis", "hat": "875", "yon": "gidis", "ad": "875", "uzunluk_m": 5000, "noktalar": [[38.40, 27.20], [38.39, 27.148]],
          "duraklar": [{"durak_id": 1, "ad": "Kolej", "enlem": 38.3985, "boylam": 27.1999, "konum_m": 0},
                       {"durak_id": 2, "ad": "Evka 1 Pazaryeri", "enlem": 38.3992, "boylam": 27.1979, "konum_m": 200},
                       {"durak_id": 3, "ad": "Şirinyer", "enlem": 38.3905, "boylam": 27.1483, "konum_m": 5000}]}]


class SahteY:
    def __init__(self, cfg):
        self.db = None
        self.yazilan = {}
        self.meta = {}

    def meta_oku(self):
        return dict(self.meta)

    def meta_yaz(self, d):
        self.meta.update(d)

    def gun_tomtom_oku(self, tarih):
        return [{"ts": f"{tarih}T08:00:00+03:00", "rota": "sirinyer_git", "yol_id": "y1", "etiket": "X", "mesafe_m": 7000, "su_an_sn": 900}]

    def gun_oku(self, tarih):
        return [], [{"ts": f"{tarih}T08:00:00+03:00", "hat": "875", "yon": "gidis", "id": "875_gidis",
                     "duraklar": [{"id": 1, "ad": "Kolej", "enlem": 1, "boylam": 1, "m": 0, "su_an": 0},
                                  {"id": 3, "ad": "Şirinyer", "enlem": 1, "boylam": 1, "m": 5000, "su_an": 1500}]}]

    def kovalari_oku(self):
        return self.yazilan.get("kova", {})

    def kova_yaz(self, a, d):
        self.yazilan.setdefault("kova", {})[a] = d

    def araliklari_oku(self):
        return {}

    def aralik_yaz(self, a, d):
        self.yazilan.setdefault("aralik", {})[a] = d

    def kalibrasyonlari_oku(self):
        return {}

    def yollar_oku(self):
        return {}

    def yollar_yaz(self, y):
        pass

    def profil_yaz(self, a, d):
        self.yazilan.setdefault("profil", {})[a] = d

    def profil_oku_hepsi(self):
        return {"araba_sirinyer_git_1_08": {"alternatifler": [{"yol_id": "y1", "su_an_sn": 1000, "mesafe_m": 7000, "etiket": "X"}]},
                "hat_875_gidis_1_08": {"hat": "875", "yon": "gidis", "duraklar": [
                    {"id": 1, "ad": "Kolej", "su_an": 0}, {"id": 2, "ad": "Evka 1 Pazaryeri", "su_an": 60},
                    {"id": 3, "ad": "Şirinyer", "su_an": 1800}]}}

    def oneri_yaz(self, a, d):
        self.yazilan.setdefault("oneri", {})[a] = d


def test_uctan_uca(monkeypatch):
    y = SahteY(None)
    cfg = {"yerler": YERLER, "konumlar": {"ev": {"enlem": 38.3969, "boylam": 27.2003}}, "saat_dilimi": "Europe/Istanbul",
           "esikler": {"orta": 1.15, "yogun": 1.4, "cok_yogun": 1.8}, "hatlar": ["875"], "statik_guncelleme_gun": 7}
    monkeypatch.setattr(oneri_gece, "ayarlar", lambda: cfg)
    monkeypatch.setattr(oneri_gece, "Yukleyici", lambda c: y)
    monkeypatch.setattr(oneri_gece, "FirestoreSayacDeposu", lambda db: None)
    monkeypatch.setattr(oneri_gece.eshot, "statik_indir", lambda *a, **k: None)
    monkeypatch.setattr(otobus, "hazirla", lambda c: HAZIR)
    monkeypatch.setattr(profil, "topla", lambda *a, **k: ({"sirinyer_git_6_08": []}, {"875_gidis_6_08": {"x": 1}}))
    monkeypatch.setattr(sys, "argv", ["oneri_gece.py", "--tarih", "2026-12-13"])
    assert oneri_gece.main() == 0
    assert "araba_sirinyer_git_y1" in y.yazilan["kova"] and "hat_875_gidis" in y.yazilan["kova"]
    assert "araba_sirinyer_git_6_08" in y.yazilan["profil"] and "hat_875_gidis_6_08" in y.yazilan["profil"]
    o = y.yazilan["oneri"]
    assert len(o) == 2 * 2 * 7
    k = o["sirinyer_git_1"]["kovalar"]["08:00"]
    assert k["araba"][0]["kaynak"] == "profil" and k["araba"][0]["sure_sn"] == 1000
    assert k["otobus"] and k["otobus"][0]["bacaklar"][0]["hat"] == "875"
    assert o["evka1_pazar_git_1"]["kovalar"]["08:00"]["araba"] == []


def test_ikinci_calisma_tekrar_eklemez(monkeypatch):
    y = SahteY(None)
    y.meta = {}
    y.meta_oku = lambda: dict(y.meta)
    y.meta_yaz = lambda d: y.meta.update(d)
    cfg = {"yerler": YERLER, "konumlar": {"ev": {"enlem": 38.3969, "boylam": 27.2003}}, "saat_dilimi": "Europe/Istanbul",
           "esikler": {"orta": 1.15, "yogun": 1.4, "cok_yogun": 1.8}, "hatlar": ["875"], "statik_guncelleme_gun": 7}
    profil_cagri = []
    monkeypatch.setattr(oneri_gece, "ayarlar", lambda: cfg)
    monkeypatch.setattr(oneri_gece, "Yukleyici", lambda c: y)
    monkeypatch.setattr(oneri_gece, "FirestoreSayacDeposu", lambda db: None)
    monkeypatch.setattr(oneri_gece.eshot, "statik_indir", lambda *a, **k: None)
    monkeypatch.setattr(otobus, "hazirla", lambda c: HAZIR)
    monkeypatch.setattr(profil, "topla", lambda *a, **k: profil_cagri.append(1) or ({}, {}))
    monkeypatch.setattr(sys, "argv", ["oneri_gece.py", "--tarih", "2026-12-13"])
    oneri_gece.main()
    oneri_gece.main()
    assert y.yazilan["kova"]["araba_sirinyer_git_y1"]["degerler"]["7"]["08:00"] == [900]
    assert len(profil_cagri) == 1
