from collector import kova


def test_kova_anahtari_gun_siniri():
    assert kova.anahtar("2026-12-14T23:45:00+03:00") == ("1", "23:30")
    assert kova.anahtar("2026-12-13T07:44:00+03:00") == ("7", "07:30")
    assert kova.anahtar("2026-12-11T08:00:00+03:00") == ("5", "08:00")


def araba(ts, sure):
    return {"ts": ts, "rota": "sirinyer_git", "yol_id": "abc", "etiket": "X Cd", "mesafe_m": 7000, "su_an_sn": sure}


def test_araba_son_8():
    doc = None
    for i in range(9):
        doc = kova.araba_ekle(doc, araba("2026-12-14T08:10:00+03:00", 900 + i))
    assert doc["degerler"]["1"]["08:00"] == list(range(901, 909))
    assert doc["rota"] == "sirinyer_git" and doc["yol_id"] == "abc" and doc["etiket"] == "X Cd"


def hat(ts, sureler):
    return {"ts": ts, "hat": "875", "yon": "gidis", "id": "875_gidis",
            "duraklar": [{"id": i, "ad": f"D{i}", "enlem": 1.0, "boylam": 2.0, "m": i * 100, "su_an": s}
                         for i, s in enumerate(sureler)]}


def test_hat_sekil():
    doc = kova.hat_ekle(None, hat("2026-12-14T08:20:00+03:00", [0, 100, 300, 400]))
    assert doc["degerler"]["1"]["08:00"] == [400]
    assert doc["sekil"]["1"]["08:00"] == [0.0, 0.25, 0.75, 1.0]
    assert [d["id"] for d in doc["duraklar"]] == [0, 1, 2, 3]


def test_hata_kaydi_atlanir():
    assert kova.araba_ekle(None, {"ts": "2026-12-14T08:10:00+03:00", "rota": "x", "hata": "limit"}) is None
