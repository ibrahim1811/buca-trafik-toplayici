from collector import aktarma


def kayit(hat, yon, duraklar):
    return {"hat": hat, "yon": yon, "id": f"{hat}_{yon}", "ad": f"{hat} {yon}", "ts": "2026-12-11T17:30:00+03:00",
            "duraklar": [{"id": i, "ad": ad, "m": m, "enlem": e, "boylam": b, "su_an": t, "normal": t, "trafiksiz": t}
                         for i, ad, m, e, b, t in duraklar]}


X = kayit("875", "gidis", [
    (1, "Kolej", 0, 38.3980, 27.2000, 0),
    (2, "Buca Belediye", 1000, 38.3900, 27.1800, 300),
    (3, "Şirinyer Aktarma", 3000, 38.3905, 27.1483, 900),
])
Y = kayit("285", "gidis", [
    (10, "Evka 1", 0, 38.4100, 27.2200, 0),
    (11, "Buca Belediye Karşı", 5000, 38.3901, 27.1801, 1200),
    (12, "Konak", 15000, 38.4180, 27.1280, 3000),
])
Z = kayit("999", "gidis", [(20, "Uzak", 0, 38.5, 27.5, 0), (21, "Konak", 9000, 38.4180, 27.1280, 2000)])


def test_aktarma_bulur():
    s = aktarma.secenekler([X, Y, Z], "kolej", "konak")
    assert s, "seçenek yok"
    a = s[0]
    assert [b["hat"] for b in a["bacaklar"]] == ["875", "285"]
    assert a["bacaklar"][0]["inis"]["id"] == 2 and a["bacaklar"][1]["binis"]["id"] == 11
    assert a["yurume_m"] < 50
    assert a["bekleme_sn"] == aktarma.VARSAYILAN_BEKLEME_SN and a["bekleme_canli"] is False
    assert a["toplam_sn"] == 300 + round(a["yurume_m"] / aktarma.YURUME_HIZI) + aktarma.VARSAYILAN_BEKLEME_SN + (3000 - 1200)


def test_yurume_siniri():
    uzak = kayit("285", "gidis", [(11, "Bir Yer", 0, 38.40, 27.17, 0), (12, "Konak", 100, 38.418, 27.128, 100)])
    assert aktarma.secenekler([X, uzak], "kolej", "konak") == []


def test_dogrudan_hat_de_listelenir():
    s = aktarma.secenekler([X, Y], "kolej", "şirinyer")
    assert s[0]["bacaklar"][0]["hat"] == "875" and len(s[0]["bacaklar"]) == 1
    assert s[0]["toplam_sn"] == 900


def test_ayni_hat_aktarma_olmaz():
    X2 = kayit("875", "donus", [(3, "Şirinyer Aktarma", 0, 38.3905, 27.1483, 0), (4, "Konak", 9000, 38.418, 27.128, 1500)])
    s = aktarma.secenekler([X, X2], "kolej", "konak")
    assert all(len({b["hat"] for b in o["bacaklar"]}) == len(o["bacaklar"]) for o in s)


def test_canli_bekleme_sonraki_otobus():
    yaklasan = [{"hat": "285", "kalan_durak": 1}, {"hat": "285", "kalan_durak": 0}, {"hat": "11", "kalan_durak": 1}]
    assert aktarma.canli_bekleme(Y, 1, 1000, yaklasan) == 200
    assert aktarma.canli_bekleme(Y, 1, 1300, yaklasan) is None


def test_canli_uygula():
    s = aktarma.secenekler([X, Y], "kolej", "konak")
    a = aktarma.canli_uygula(s[0], [X, Y], [{"hat": "285", "kalan_durak": 1}])
    assert a["bekleme_canli"] is True
    assert a["bekleme_sn"] == 1200 - 0 - (300 + round(a["yurume_m"] / aktarma.YURUME_HIZI))


def test_tam_ad_oncelikli():
    k = kayit("285", "gidis", [(1, "Kolej", 0, 38.39, 27.2, 0), (2, "Konak Anadolu Lisesi", 1, 38.41, 27.13, 100),
                               (3, "Konak", 2, 38.418, 27.128, 400)])
    s = aktarma.secenekler([k], "kolej", "konak")
    assert s[0]["bacaklar"][0]["inis"]["id"] == 3
