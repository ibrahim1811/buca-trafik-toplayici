from collector.eshot import KonumSecici


def k(enlem, oid=1):
    return {"otobus_id": oid, "enlem": enlem, "boylam": 27.1, "yon": 1}


def sec(s, *enlemler):
    return [b["enlem"] for b in s.sec("875", [k(e) for e in enlemler])]


def test_donmus_kayit_sirasindan_bagimsiz_elenir():
    s = KonumSecici()
    assert sec(s, 38.1, 38.5) == []
    assert sec(s, 38.1, 38.6) == [38.6]
    assert sec(s, 38.7, 38.1) == [38.7]
    assert sec(s, 38.7, 38.1) == [38.7]


def test_canli_kayit_kaybolunca_donmusa_donulmez():
    s = KonumSecici()
    sec(s, 38.1, 38.5)
    sec(s, 38.1, 38.6)
    assert sec(s, 38.1) == []
    assert sec(s, 38.1, 38.8) == [38.8]


def test_tek_kayitli_otobus_oldugu_gibi_alinir():
    assert sec(KonumSecici(), 38.1) == [38.1]
