from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from collector import otobus, profil, tomtom

TZ = ZoneInfo("Europe/Istanbul")
CFG = {"saat_dilimi": "Europe/Istanbul", "esikler": {"orta": 1.15, "yogun": 1.4, "cok_yogun": 1.8},
       "konumlar": {"ev": {"enlem": 1.0, "boylam": 1.0}},
       "yerler": [{"id": "x", "enlem": 2.0, "boylam": 2.0, "araba": True}]}
HY = [{"id": "875_gidis", "hat": "875", "yon": "gidis"}]


def test_saatler_gecmis_atlanir():
    s = profil.saatler(date(2026, 12, 12), CFG, datetime(2026, 12, 12, 9, 30, tzinfo=TZ))
    assert s[0] == "2026-12-12T10:00:00+03:00" and s[-1] == "2026-12-12T23:00:00+03:00" and len(s) == 14
    assert len(profil.saatler(date(2026, 12, 12), CFG, datetime(2026, 12, 12, 0, 30, tzinfo=TZ))) == 18


def kur(monkeypatch, patla_sonra=None):
    cagri = []

    def alt(sayac, a, b, depart_at="now"):
        cagri.append(("araba", depart_at))
        if patla_sonra and len(cagri) > patla_sonra:
            raise tomtom.KotaHatasi("dolu")
        return [{"ozet": {"travelTimeInSeconds": 900, "lengthInMeters": 7000}, "noktalar": [[1, 1], [2, 2]], "talimatlar": []}]

    def sorgula(sayac, hy, depart_at="now"):
        cagri.append(("hat", depart_at))
        if patla_sonra and len(cagri) > patla_sonra:
            raise tomtom.KotaHatasi("dolu")
        return {"travelTimeInSeconds": 1800}, []

    monkeypatch.setattr(tomtom, "rota_alternatifleri", alt)
    monkeypatch.setattr(otobus, "sorgula", sorgula)
    monkeypatch.setattr(otobus, "kayit", lambda hy, an, oz, pr, es, kal=None: {"id": hy["id"], "ts": an.isoformat()})
    return cagri


def test_topla_hepsi(monkeypatch):
    cagri = kur(monkeypatch)
    araba, hat = profil.topla(CFG, None, HY, date(2026, 12, 12), {}, {}, datetime(2026, 12, 12, 0, 30, tzinfo=TZ))
    assert len(cagri) == 18 * 3
    assert "x_git_6_08" in araba and "875_gidis_6_08" in hat
    assert all(d.startswith("2026-12-12T") for _, d in cagri)
    assert araba["x_git_6_08"][0]["ts"] == "2026-12-12T08:00:00+03:00"


def test_kota_dolunca_durur(monkeypatch):
    cagri = kur(monkeypatch, patla_sonra=4)
    araba, hat = profil.topla(CFG, None, HY, date(2026, 12, 12), {}, {}, datetime(2026, 12, 12, 0, 30, tzinfo=TZ))
    assert len(cagri) == 5 and len(araba) + len(hat) == 4


def test_profil_uc_haftada_tum_saatleri_tarar():
    cfg = {**CFG, "profil_bolum": 3}
    haftalar = [profil.gece_saatleri(date(2026, 12, 24) + timedelta(weeks=i), cfg) for i in range(3)]
    assert all(len(h) == 6 for h in haftalar)
    assert sorted(sum(haftalar, [])) == list(range(6, 24))
