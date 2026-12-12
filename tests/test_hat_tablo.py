from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from collector import hat_tablo
from collector.ag import BOYLAM_M

TZ = ZoneInfo("Europe/Istanbul")
T0 = datetime(2026, 12, 11, 8, 0, tzinfo=TZ).timestamp()
ADIM = 100 / BOYLAM_M
HY = {"hat": "9", "yon": "gidis", "id": "9_gidis", "ad": "A → B", "uzunluk_m": 10000,
      "noktalar": [[38.4, 27.0 + i * ADIM] for i in range(101)],
      "duraklar": [{"durak_id": i + 1, "ad": f"D{i + 1}", "enlem": 38.4, "boylam": 27.0 + i * 49 * ADIM, "konum_m": i * 4900} for i in range(3)]}


def _kayitlar():
    k = []
    for otobus, bas in ((1, 0), (2, 1200)):
        for i in range(5):
            t = T0 + bas + i * 500
            k.append({"hat": "9", "ts": datetime.fromtimestamp(t, TZ).isoformat(),
                      "otobusler": [{"otobus_id": otobus, "enlem": 38.4, "boylam": 27.0 + i * 25 * ADIM, "yon": 1}]})
    return k


def test_hesapla():
    s = hat_tablo.hesapla([HY], _kayitlar())
    h = s["9_gidis"]
    b = h["bolum"]["hi_08"]
    assert len(b) == 2 and all(len(x) == 2 and x[0] == pytest.approx(980, rel=0.01) for x in b)
    assert h["aralik"]["hi_08"] == [pytest.approx(1200, abs=1)]


def test_birlestir_ve_belge():
    yeni = hat_tablo.hesapla([HY], _kayitlar())
    doc = hat_tablo.birlestir(None, HY, yeni["9_gidis"], "2026-12-11")
    assert doc["bolum"]["hi_08"] == pytest.approx([980, 980], rel=0.01) and doc["aralik"]["hi_08"] == pytest.approx(1200, abs=1)
    assert [d["id"] for d in doc["duraklar"]] == [1, 2, 3]
    doc["bolum"]["hi_08"] = [2000.0, None]
    doc2 = hat_tablo.birlestir(doc, HY, yeni["9_gidis"], "2026-12-12")
    assert doc2["bolum"]["hi_08"] == pytest.approx([1745, 980], rel=0.01) and doc2["tarihler"] == ["2026-12-11", "2026-12-12"]
    assert hat_tablo.birlestir(doc2, HY, yeni["9_gidis"], "2026-12-12") is doc2


def test_durak_listesi_degisince_eski_bolum_tasinmaz():
    eski = hat_tablo.birlestir(None, HY, {"bolum": {"hi_08": [[100.0], [100.0]]}}, "2026-12-11")
    degisen = {**HY, "duraklar": [{**d, "durak_id": d["durak_id"] + 100} for d in HY["duraklar"]]}
    assert hat_tablo.birlestir(eski, degisen, {}, "2026-12-12")["bolum"] == {}
