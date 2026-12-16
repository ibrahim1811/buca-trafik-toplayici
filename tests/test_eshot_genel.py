import gzip
import json

import eshot_genel
from collector.eshot import EshotHatasi


def test_topla_tur_ve_hata():
    saat = [0.0]

    def simdi():
        return saat[0]

    def bekle(sn):
        saat[0] += sn

    def konum(hat):
        saat[0] += 1
        if hat == "2":
            raise EshotHatasi("yok")
        return [{"otobus_id": 7, "enlem": 38.123456, "boylam": 27.1, "yon": 1}], {}

    turlar = eshot_genel.topla(["1", "2"], bitis=5.0, simdi_fn=simdi, konum_fn=konum, bekle_fn=bekle, aralik_sn=1.5)
    assert len(turlar) == 2
    assert turlar[0]["hatlar"]["1"]["o"] == [[7, 38.12346, 27.1, 1]] and "2" not in turlar[0]["hatlar"]


def test_konum_kayitlari():
    turlar = [{"hatlar": {"1": {"t": int(__import__("datetime").datetime.fromisoformat("2026-12-11T14:00:00+03:00").timestamp()), "o": [[7, 38.1, 27.1, 1]]}}}]
    k = eshot_genel.konum_kayitlari(turlar, "Europe/Istanbul")
    assert k == [{"hat": "1", "ts": "2026-12-11T14:00:00+03:00", "otobusler": [{"otobus_id": 7, "enlem": 38.1, "boylam": 27.1, "yon": 1}]}]


def test_kaydet_yukle(tmp_path, monkeypatch):
    yuklenen = []
    monkeypatch.setattr(eshot_genel.arsiv, "yukle", lambda tag, dosyalar, repo=None: yuklenen.append((tag, dosyalar)))
    eshot_genel.kaydet([{"hatlar": {}}], tmp_path, "2026-12-11", "0900")
    assert yuklenen[0][0] == "eshot-2026-12-11"
    assert json.loads(gzip.decompress(yuklenen[0][1][0].read_bytes())) == [{"hatlar": {}}]


def test_ardisik_hatada_geri_cekilir():
    saat, bekleyisler = [0.0], []

    def bekle(sn):
        bekleyisler.append(sn)
        saat[0] += sn

    def konum(hat):
        saat[0] += 0.1
        raise ConnectionError("429")

    eshot_genel.topla([str(i) for i in range(12)], bitis=300.0, simdi_fn=lambda: saat[0], konum_fn=konum, bekle_fn=bekle, aralik_sn=1.0)
    assert eshot_genel.GERI_CEKILME_SN in bekleyisler


def test_hat_hatasi_geri_cekilme_tetiklemez():
    saat, bekleyisler = [0.0], []

    def bekle(sn):
        bekleyisler.append(sn)
        saat[0] += sn

    def konum(hat):
        saat[0] += 0.1
        raise EshotHatasi("hat yok")

    eshot_genel.topla([str(i) for i in range(12)], bitis=30.0, simdi_fn=lambda: saat[0], konum_fn=konum, bekle_fn=bekle, aralik_sn=1.0)
    assert eshot_genel.GERI_CEKILME_SN not in bekleyisler


def test_geri_cekilme_bitisi_asmaz():
    saat, bekleyisler = [0.0], []

    def bekle(sn):
        bekleyisler.append(sn)
        saat[0] += sn

    def konum(hat):
        saat[0] += 0.1
        raise ConnectionError("429")

    eshot_genel.topla([str(i) for i in range(12)], bitis=12.0, simdi_fn=lambda: saat[0], konum_fn=konum, bekle_fn=bekle, aralik_sn=1.0)
    assert max(bekleyisler) <= 12.0


def _yetki_kosusu(reddet):
    saat, cagri = [0.0], []

    def konum(hat):
        cagri.append(saat[0])
        saat[0] += 0.1
        if reddet(cagri[-1]):
            raise EshotHatasi("İZTEK HTTP 401")
        return [{"otobus_id": 1, "enlem": 38.4, "boylam": 27.1}], None

    turlar = eshot_genel.topla([str(i) for i in range(20)], bitis=1000.0, simdi_fn=lambda: saat[0], konum_fn=konum,
                               bekle_fn=lambda s: saat.__setitem__(0, saat[0] + s), aralik_sn=1.0)
    return turlar, cagri, saat[0]


def test_yetki_hatasinda_bekleyip_tek_istekle_dener():
    _, cagri, son = _yetki_kosusu(lambda t: True)
    assert son >= 1000.0
    assert len(cagri) <= eshot_genel.ENGEL_ESIGI + 1000 / eshot_genel.GERI_CEKILME_SN
    assert all(b - a >= eshot_genel.GERI_CEKILME_SN for a, b in zip(cagri[2:], cagri[3:]))


def test_yetki_kesintisi_bitince_toplama_surer():
    turlar, cagri, _ = _yetki_kosusu(lambda t: 100 <= t < 520)
    assert sum(100 <= t < 520 for t in cagri) <= 7
    assert sum(t >= 520 for t in cagri) > 300
    assert turlar[-1]["hatlar"]


def test_grup_donusumlu():
    from datetime import datetime
    hatlar = [str(i) for i in range(100)]
    g1 = eshot_genel.grup(hatlar, datetime(2026, 12, 11, 8))
    g2 = eshot_genel.grup(hatlar, datetime(2026, 12, 11, 9))
    assert len(g1) <= eshot_genel.GRUP_BOYU and not set(g1) & set(g2)
    tum = set()
    for s in range(24):
        tum |= set(eshot_genel.grup(hatlar, datetime(2026, 12, 11, s)))
    assert tum == set(hatlar)


def test_grup_her_gun_kayar_ve_tum_saatleri_gezer():
    from datetime import datetime, timedelta
    hatlar = [str(i) for i in range(448)]
    saatler = {}
    for g in range(12):
        for s in range(6, 24):
            ilk = eshot_genel.grup(hatlar, datetime(2026, 12, 25, s, 59, 30) + timedelta(days=g))[0]
            saatler.setdefault(ilk, set()).add(s)
    assert len(saatler) == 12
    assert all(v == set(range(6, 24)) for v in saatler.values())


def test_acilistan_hemen_once_baslayan_is_bloku_kacirmaz():
    from datetime import datetime
    cfg = {"calisma_baslangic": "06:00", "calisma_bitis": "24:00"}
    saat = iter([datetime(2026, 12, 16, 5, 59, 57), datetime(2026, 12, 16, 6, 0, 2)])
    an = eshot_genel.acilisi_bekle(datetime(2026, 12, 16, 5, 59, 52), datetime(2026, 12, 16, 6, 59, 30), cfg,
                                   simdi_fn=lambda c: next(saat), bekle_fn=lambda s: None)
    assert an == datetime(2026, 12, 16, 6, 0, 2)
    assert eshot_genel.acilisi_bekle(datetime(2026, 12, 16, 3, 0, 5), datetime(2026, 12, 16, 3, 59, 30), cfg) is None
