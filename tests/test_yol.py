import bulut
from collector import tomtom, yol


def cizgi(lat0, lon0, lat1, lon1, n=60):
    return [[lat0 + (lat1 - lat0) * i / n, lon0 + (lon1 - lon0) * i / n] for i in range(n + 1)]


A = cizgi(38.3969, 27.2003, 38.3905, 27.1483)
B = cizgi(38.3969, 27.2003, 38.3700, 27.1700) + cizgi(38.3700, 27.1700, 38.3905, 27.1483)


def test_ayni_yol_ayni_id():
    bilinen = {}
    i1 = yol.eslestir(yol.hucreler(A), bilinen)
    bilinen[i1] = yol.hucreler(A)
    kaymis = [[p[0] + 0.00045, p[1]] for p in A]
    assert yol.eslestir(yol.hucreler(kaymis), bilinen) == i1


def test_farkli_yol_farkli_id():
    bilinen = {}
    i1 = yol.eslestir(yol.hucreler(A), bilinen)
    bilinen[i1] = yol.hucreler(A)
    assert yol.eslestir(yol.hucreler(B), bilinen) != i1


def test_etiket_en_uzun_iki():
    t = [{"street": "Menderes Cd", "routeOffsetInMeters": 0}, {"street": "Kısa Sk", "routeOffsetInMeters": 3000},
         {"street": "Şehitler Cd", "routeOffsetInMeters": 3100}, {"street": "Menderes Cd", "routeOffsetInMeters": 5000}]
    assert yol.etiket(t, 7000) == "Menderes Cd + Şehitler Cd"
    assert yol.etiket([], 100) == "isimsiz yol"


def rota(sure, noktalar):
    return {"summary": {"travelTimeInSeconds": sure, "noTrafficTravelTimeInSeconds": sure, "lengthInMeters": 7000},
            "legs": [{"points": [{"latitude": a, "longitude": b} for a, b in noktalar]}],
            "guidance": {"instructions": [{"street": "X Cd", "routeOffsetInMeters": 0}]}}


def test_alternatifsiz(monkeypatch):
    monkeypatch.setattr(tomtom, "_get", lambda s, u, p: {"routes": [rota(900, A)]})
    r = tomtom.rota_alternatifleri(None, {"enlem": 1, "boylam": 1}, {"enlem": 2, "boylam": 2})
    assert len(r) == 1 and r[0]["ozet"]["travelTimeInSeconds"] == 900 and len(r[0]["noktalar"]) == len(A)


def test_tomtom_turu_alternatifli(monkeypatch):
    monkeypatch.setattr(tomtom, "_get", lambda s, u, p: {"routes": [rota(900, A), rota(1000, B)]})
    cfg = {"konumlar": {"ev": {"enlem": 38.3969, "boylam": 27.2003}},
           "yerler": [{"id": "sirinyer", "enlem": 38.3905, "boylam": 27.1483, "araba": True}],
           "esikler": {"orta": 1.15, "yogun": 1.4, "cok_yogun": 1.8}}
    yollar = {}
    k = bulut.tomtom_turu(cfg, None, "2026-12-11T08:00:00+03:00", yollar)
    assert [x["rota"] for x in k] == ["sirinyer_git", "sirinyer_git", "sirinyer_don", "sirinyer_don"]
    assert [x["alternatif"] for x in k[:2]] == [0, 1]
    assert k[0]["yol_id"] != k[1]["yol_id"]
    assert k[0]["etiket"] == "X Cd"
    assert set(yollar["sirinyer_git"]) == {k[0]["yol_id"], k[1]["yol_id"]}


def test_ayni_yanit_farkli_kimlik():
    rota = {"id": "r", "hedef": "h", "yon": "git"}
    kaymis = [[p[0] + 0.0003, p[1]] for p in A]
    alt = [{"ozet": {"travelTimeInSeconds": 900}, "noktalar": A, "talimatlar": []},
           {"ozet": {"travelTimeInSeconds": 950}, "noktalar": kaymis, "talimatlar": []}]
    yollar = {}
    k = yol.araba_kayitlari(rota, "ts", alt, {}, yollar)
    assert k[0]["yol_id"] != k[1]["yol_id"]
