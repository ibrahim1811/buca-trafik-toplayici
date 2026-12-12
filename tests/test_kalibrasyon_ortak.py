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


def test_carpan_az_ornekte_bire_yaklasir_ve_genel_icin_cok_ornek_ister():
    from datetime import datetime
    an = datetime(2026, 12, 14, 13)
    assert kalibrasyon.carpan({"kovalar": {"genel": {"0": {"f": 0.6, "n": 6}}}}, 0, an) == (1.0, 0)
    assert kalibrasyon.carpan({"kovalar": {"hi_13": {"0": {"f": 0.6, "n": 5}}}}, 0, an) == (0.8, 5)
    assert kalibrasyon.carpan({"kovalar": {"genel": {"0": {"f": 0.6, "n": 45}}}}, 0, an) == (0.64, 45)


def test_ayni_gun_iki_kez_ogrenilmez():
    hy = {"bolum_sinirlari": [50, 2000]}
    doc = kalibrasyon.guncelle(None, hy, {"hi_13": {"0": [1.2, 1.2, 1.2]}}, "2026-12-12")
    doc = kalibrasyon.guncelle(doc, hy, {"hi_13": {"0": [1.2, 1.2, 1.2]}}, "2026-12-12")
    assert doc["kovalar"]["hi_13"]["0"]["n"] == 3


def test_seferler_imkansiz_sicramada_bolunur():
    iz = [(60.0 * i, 400.0 * i) for i in range(5)] + [(60.0 * i, 400.0 * i + 4000) for i in range(5, 10)]
    assert [len(s) for s in kalibrasyon.seferler(iz)] == [5, 5]


def test_eski_surum_kalibrasyon_sifirlanir():
    eski = {"bolum_sinirlari": [50, 2000], "kovalar": {"hi_13": {"0": {"f": 0.5, "n": 40}}}}
    doc = kalibrasyon.guncelle(eski, {"bolum_sinirlari": [50, 2000]}, {"hi_13": {"0": [1.2]}}, "2026-12-12")
    assert doc["surum"] == kalibrasyon.SURUM and doc["kovalar"]["hi_13"]["0"] == {"f": 1.2, "n": 1}
