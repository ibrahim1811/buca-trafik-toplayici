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


def test_yetki_hatasinda_durur():
    saat, cagri = [0.0], []

    def konum(hat):
        cagri.append(hat)
        saat[0] += 0.1
        raise EshotHatasi("İZTEK HTTP 401")

    eshot_genel.topla([str(i) for i in range(20)], bitis=1000.0, simdi_fn=lambda: saat[0], konum_fn=konum,
                      bekle_fn=lambda s: saat.__setitem__(0, saat[0] + s), aralik_sn=1.0)
    assert len(cagri) == eshot_genel.ENGEL_ESIGI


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
