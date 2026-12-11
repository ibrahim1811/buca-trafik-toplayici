from datetime import datetime
from zoneinfo import ZoneInfo

from collector import otobus_ag as O
from collector.ag import BOYLAM_M

TZ = ZoneInfo("Europe/Istanbul")
AN = datetime(2026, 12, 11, 8, 10, tzinfo=TZ)
M = 1 / BOYLAM_M


def _d(i, ad, m):
    return {"id": i, "ad": ad, "m": m, "enlem": 38.4, "boylam": 27.0 + m * M}


def _hat(hat, duraklar, bolum, aralik=600):
    return {"hat": hat, "yon": "gidis", "duraklar": duraklar, "aralik": {"hi_08": aralik}, "bolum": {"hi_08": bolum}}


HATLAR = {
    "1_gidis": _hat("1", [_d(1, "A", 0), _d(2, "B", 1000), _d(3, "C", 2000)], [120, 120]),
    "2_gidis": {**_hat("2", [_d(4, "C2", 2100), _d(5, "D", 4000)], [200]), "duraklar": [_d(4, "C2", 2100), _d(5, "D", 4000)]},
    "3_gidis": _hat("3", [_d(6, "A3", 50), _d(7, "D3", 4050)], [2400], aralik=1200),
}
BAS = (38.4, 27.0 - 100 * M)
BIT = (38.4, 27.0 + 4100 * M)


def test_aktarmali_en_iyi():
    s = O.rota(O.kur(HATLAR), BAS, BIT, AN)
    assert [b["hat"] for b in s[0]["bacaklar"]] == ["1", "2"]
    assert s[0]["bacaklar"][0]["binis"]["ad"] == "A" and s[0]["bacaklar"][1]["inis"]["ad"] == "D"
    assert any([b["hat"] for b in x["bacaklar"]] == ["3"] for x in s)
    ilk = s[0]
    assert ilk["sure_sn"] == round(ilk["yurume_sn"] + ilk["bekleme_sn"] + sum(b["sure_sn"] for b in ilk["bacaklar"]))


def test_ulasilamaz():
    assert O.rota(O.kur(HATLAR), BAS, (38.5, 27.5), AN) == []


def test_veri_yoksa_varsayilan():
    h = {"9_gidis": {"hat": "9", "yon": "gidis", "duraklar": [_d(1, "A", 0), _d(2, "B", 3000)], "aralik": {}, "bolum": {}}}
    s = O.rota(O.kur(h), (38.4, 27.0), (38.4, 27.0 + 3000 * M), AN)
    assert s[0]["bekleme_sn"] == O.VARSAYILAN_BEKLEME_SN / 2 or s[0]["bekleme_sn"] == O.VARSAYILAN_BEKLEME_SN
    assert abs(s[0]["bacaklar"][0]["sure_sn"] - 3000 / O.VARSAYILAN_HIZ_MS) < 2
