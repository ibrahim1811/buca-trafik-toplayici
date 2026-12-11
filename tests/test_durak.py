from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from collector import otobus

ESIK = {"orta": 1.15, "yogun": 1.4, "cok_yogun": 1.8}
AN = datetime(2026, 12, 11, 12, tzinfo=ZoneInfo("Europe/Istanbul"))


def hy():
    return {
        "hat": "875", "yon": "gidis", "id": "875_gidis", "ad": "EVKA 1 → ŞİRİNYER",
        "uzunluk_m": 3000, "bolum_sinirlari": [],
        "duraklar": [
            {"durak_id": 1, "ad": "Evka 1", "konum_m": 0},
            {"durak_id": 2, "ad": "Kolej", "konum_m": 1000, "enlem": 38.398, "boylam": 27.2},
            {"durak_id": 3, "ad": "Buca Belediye", "konum_m": 2000},
            {"durak_id": 4, "ad": "Şirinyer Aktarma", "konum_m": 3000},
        ],
        "binis": None,
    }


def ozet():
    return {"travelTimeInSeconds": 600, "noTrafficTravelTimeInSeconds": 450,
            "historicTrafficTravelTimeInSeconds": 660, "lengthInMeters": 3000}


def progress():
    return [{"distanceInMeters": 0, "travelTimeInSeconds": 0}, {"distanceInMeters": 3000, "travelTimeInSeconds": 600}]


def test_kayitta_her_durak_birikimli():
    k = otobus.kayit(hy(), AN, ozet(), progress(), ESIK)
    d = k["duraklar"]
    assert [x["id"] for x in d] == [1, 2, 3, 4]
    assert d[0]["su_an"] == 0
    assert d[0]["su_an"] < d[1]["su_an"] < d[2]["su_an"] < d[3]["su_an"]
    assert d[3]["su_an"] == pytest.approx(k["otobus"]["su_an_sn"], abs=60)
    assert {"m", "ad", "normal", "trafiksiz"} <= set(d[1])
    assert d[1]["enlem"] == 38.398 and d[0]["enlem"] is None


def test_durak_arasi_isimle():
    k = otobus.kayit(hy(), AN, ozet(), progress(), ESIK)
    r = otobus.durak_arasi(k, "kolej", "şirinyer")
    d = {x["id"]: x for x in k["duraklar"]}
    assert r["binis"]["id"] == 2 and r["inis"]["id"] == 4
    assert r["su_an_sn"] == d[4]["su_an"] - d[2]["su_an"]
    assert r["durak"] == 2


def test_durak_arasi_idle():
    k = otobus.kayit(hy(), AN, ozet(), progress(), ESIK)
    assert otobus.durak_arasi(k, 1, 3)["inis"]["ad"] == "Buca Belediye"


def test_durak_arasi_ters_yon_none():
    k = otobus.kayit(hy(), AN, ozet(), progress(), ESIK)
    assert otobus.durak_arasi(k, "şirinyer", "kolej") is None


def test_durak_arasi_bilinmeyen_none():
    k = otobus.kayit(hy(), AN, ozet(), progress(), ESIK)
    assert otobus.durak_arasi(k, "kolej", "yok böyle") is None


def test_durak_arasi_tam_ad_oncelikli():
    h = hy()
    h["duraklar"][2]["ad"] = "Şirinyer PTT"
    h["duraklar"][3]["ad"] = "Şirinyer"
    k = otobus.kayit(h, AN, ozet(), progress(), ESIK)
    assert otobus.durak_arasi(k, "kolej", "şirinyer")["inis"]["id"] == 4
