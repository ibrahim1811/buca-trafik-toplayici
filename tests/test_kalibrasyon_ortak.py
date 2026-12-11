from collector import kalibrasyon


def test_ortak_tamamla_eksik_hatta_agirlikli_ortalama_verir():
    kal = {"875_gidis": {"kovalar": {"hi_08": {"0": {"f": 0.8, "n": 10}, "1": {"f": 1.0, "n": 10}}}},
           "284_gidis": {"kovalar": {"hi_08": {"0": {"f": 1.2, "n": 20}}}}}
    tam, eksik = kalibrasyon.ortak_tamamla(kal, ["875_gidis", "284_gidis", "285_gidis"])
    assert eksik == ["285_gidis"]
    assert tam["285_gidis"]["kovalar"]["hi_08"]["4"] == {"f": 1.05, "n": 40}
    assert tam["875_gidis"] is kal["875_gidis"]


def test_ortak_tamamla_veri_yoksa_dokunmaz():
    assert kalibrasyon.ortak_tamamla({}, ["285_gidis"]) == ({}, [])


def test_hareket_ozeti_donmus_otobusu_ayirir():
    k = [{"hat": "285", "otobusler": [{"otobus_id": 1, "enlem": 38.4, "boylam": 27.1}]}] * 10
    k += [{"hat": "285", "otobusler": [{"otobus_id": 2, "enlem": 38.4 + i / 1000, "boylam": 27.1}]} for i in range(6)]
    assert kalibrasyon.hareket_ozeti("285", k) == (2, 1)
