import json

from collector import oneri


def adoc(yol_id, degerler, etiket="X Cd"):
    return {"rota": "sirinyer_git", "yol_id": yol_id, "etiket": etiket, "mesafe_m": 7000, "degerler": degerler}


def prof(sure, yol_id="y1"):
    return {"alternatifler": [{"yol_id": yol_id, "su_an_sn": sure, "mesafe_m": 7000, "etiket": "X Cd"}]}


def test_olcum_medyan():
    k = [adoc("y1", {"1": {"08:00": [900, 1000, 1100]}})]
    s = oneri.araba_secenekleri(k, {}, "sirinyer_git", "1", "08:00")
    assert s[0]["sure_sn"] == 1000 and s[0]["kaynak"] == "olcum" and s[0]["n"] == 3 and s[0]["p80_sn"] >= 1000


def test_profil_orani():
    k = [adoc("y1", {"1": {"08:00": [900, 1000]}, "2": {"09:00": [1100]}})]
    p = {"araba_sirinyer_git_1_08": prof(900), "araba_sirinyer_git_2_09": prof(1000)}
    s = oneri.araba_secenekleri(k, p, "sirinyer_git", "1", "08:00")
    assert s[0]["kaynak"] == "profil" and s[0]["sure_sn"] == round(900 * (950 / 900 + 1100 / 1000) / 2)


def test_veri_yok_bos():
    assert oneri.araba_secenekleri([], {}, "sirinyer_git", "1", "08:00") == []
    assert oneri.otobus_secenekleri([], {}, lambda h: 600) == []


def test_sadece_profildeki_yol():
    s = oneri.araba_secenekleri([], {"araba_sirinyer_git_1_08": prof(800, "y9")}, "sirinyer_git", "1", "08:30")
    assert s[0]["yol_id"] == "y9" and s[0]["sure_sn"] == 800


def kayit(hat, duraklar):
    return {"hat": hat, "yon": "gidis", "ad": hat, "kaynak": "olcum", "n": 3,
            "duraklar": [{"id": i, "ad": ad, "enlem": e, "boylam": b, "su_an": t} for i, ad, e, b, t in duraklar]}


EV = {"enlem": 38.3990, "boylam": 27.2000}
HEDEF = {"enlem": 38.4180, "boylam": 27.1280}
K1 = kayit("875", [(1, "Kolej", 38.4017, 27.2000, 0), (2, "Belediye", 38.3900, 27.1800, 300), (3, "Şirinyer", 38.39, 27.148, 900)])
K2 = kayit("285", [(11, "Belediye K", 38.3901, 27.1801, 1200), (12, "Konak", 38.4180, 27.1280, 3000)])


def test_kapidan_kapiya():
    yapi = oneri.otobus_yapisi([K1, K2], EV, None, HEDEF, [12])
    s = oneri.otobus_secenekleri(yapi, {"875_gidis": K1, "285_gidis": K2}, lambda hy: 300)
    a = s[0]
    assert [b["hat"] for b in a["bacaklar"]] == ["875", "285"]
    y1 = round(300 * 1.3)
    assert abs(a["yurume_m"] - (y1 + round(14 * 1.3))) <= 5
    assert a["bekleme_sn"] == 600
    assert abs(a["sure_sn"] - (round(a["yurume_m"] / 1.2) + 600 + 300 + 1800)) <= 2


def test_belge_boyutu():
    araba = [{"yol_id": f"y{i}", "etiket": "Menderes Cd + Şehitler Cd", "sure_sn": 1000, "p80_sn": 1100,
              "mesafe_m": 7000, "kaynak": "olcum", "n": 8} for i in range(3)]
    otob = [{"bacaklar": [{"hat": "875", "yon": "gidis", "binis": {"id": 1, "ad": "Kolej"}, "inis": {"id": 2, "ad": "Şirinyer Aktarma"},
                           "durak": 30, "sure_sn": 1800}] * 2, "bekleme_sn": 600, "yurume_m": 400, "sure_sn": 3000,
             "kaynak": "profil", "n": 0}] * 5
    kovalar = {f"{h:02d}:{m:02d}": {"araba": araba, "otobus": otob} for h in range(6, 24) for m in (0, 30)}
    d = oneri.belge("sirinyer", "git", "1", kovalar)
    assert len(json.dumps(d, ensure_ascii=False).encode()) < 900_000
    assert d["en_iyi"]["araba"][0]["sure_sn"] == 1000 and len(d["en_iyi"]["otobus"]) == 3


def test_hat_kaydi_olcum_ve_profil():
    kd = {"hat": "875", "yon": "gidis", "duraklar": [{"id": 1, "ad": "A"}, {"id": 2, "ad": "B"}],
          "degerler": {"1": {"08:00": [1000, 1200, 1100]}, "2": {"08:00": [1000]}},
          "sekil": {"1": {"08:00": [0.0, 1.0]}, "2": {"08:00": [0.0, 1.0]}}}
    k = oneri.hat_kaydi(kd, None, "1", "08:00")
    assert k["kaynak"] == "olcum" and k["duraklar"][1]["su_an"] == 1100
    prof = {"hat": "875", "yon": "gidis", "duraklar": [{"id": 1, "ad": "A", "su_an": 0}, {"id": 2, "ad": "B", "su_an": 800}]}
    oran = oneri.hat_orani(kd, {"hat_875_gidis_2_08": prof}, "875_gidis")
    assert oran == 1.25
    k2 = oneri.hat_kaydi(kd, prof, "2", "08:00", oran)
    assert k2["kaynak"] == "profil" and k2["duraklar"][1]["su_an"] == 1000


def test_hedefe_yakin_durak_da_kabul():
    yapi = oneri.otobus_yapisi([K1], EV, None, {"enlem": 38.3901, "boylam": 27.1482}, [999])
    s = oneri.otobus_secenekleri(yapi, {"875_gidis": K1}, lambda hy: 300)
    assert s and s[0]["bacaklar"][0]["inis"]["id"] == 3
