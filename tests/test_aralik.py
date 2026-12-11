from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from collector import aralik

TZ = ZoneInfo("Europe/Istanbul")
HY = {"hat": "875", "yon": "gidis", "id": "875_gidis", "uzunluk_m": 5560,
      "noktalar": [[38.40, 27.20 + i * 0.001] for i in range(65)]}


def iz(otobus_id, bas: datetime):
    kayitlar = []
    for dk in range(0, 30):
        boylam = 27.20 + dk * 0.002
        if boylam > 27.264:
            break
        kayitlar.append((bas + timedelta(minutes=dk), otobus_id, 38.40, boylam))
    return kayitlar


def konumlar(seferler):
    tum = sorted(p for s in seferler for p in s)
    by_ts = {}
    for t, oid, e, b in tum:
        by_ts.setdefault(t, []).append({"otobus_id": oid, "enlem": e, "boylam": b})
    return [{"hat": "875", "ts": t.isoformat(), "otobusler": o} for t, o in by_ts.items()]


def test_aralik_ornekleri():
    bas = datetime(2026, 12, 14, 8, 0, tzinfo=TZ)
    k = konumlar([iz(1, bas), iz(2, bas + timedelta(minutes=10)), iz(3, bas + timedelta(minutes=20))])
    orn = aralik.ornekler([HY], k)
    v = orn["875_gidis"]["hi_08"]
    assert len(v) == 2 and all(abs(x - 600) < 5 for x in v)


def test_bekleme_yarisi():
    doc = aralik.guncelle(None, {"hi_08": [600, 600]})
    assert aralik.bekleme_sn(doc, datetime(2026, 12, 15, 8, 30, tzinfo=TZ)) == 300
    assert aralik.bekleme_sn(doc, datetime(2026, 12, 15, 14, 0, tzinfo=TZ)) == 300


def test_aralik_yok_varsayilan():
    assert aralik.bekleme_sn(None, datetime(2026, 12, 15, 8, 0, tzinfo=TZ)) == 600


def test_guncelle_sinir():
    doc = aralik.guncelle(None, {"hi_08": list(range(25))})
    doc = aralik.guncelle(doc, {"hi_08": list(range(100, 110))})
    assert len(doc["kovalar"]["hi_08"]) == 30 and doc["kovalar"]["hi_08"][-1] == 109
