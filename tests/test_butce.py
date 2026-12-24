from datetime import datetime

import bulut
from collector import config as C
from collector import profil
from collector.zamanlama import butce_izni, gun_orani, tomtom_izni, yogun_gun_orani

CFG = {"calisma_baslangic": "06:00", "calisma_bitis": "24:00"}


def t(saat, dk=0):
    return datetime(2026, 12, 21, saat, dk)


def test_gun_orani():
    assert gun_orani(t(6), CFG) == 0
    assert gun_orani(t(15), CFG) == 0.5
    assert gun_orani(t(23, 59), CFG) < 1
    assert gun_orani(t(3), CFG) == 1.0


def test_butce_gune_yayilir():
    assert butce_izni(0, 645, t(6), CFG, 15)
    assert not butce_izni(100, 645, t(6), CFG, 15)
    assert butce_izni(300, 645, t(15), CFG, 15)
    assert not butce_izni(340, 645, t(15), CFG, 15)
    assert not butce_izni(645, 645, t(23, 50), CFG, 15)


def test_kota_31_gune_bolunur(monkeypatch):
    monkeypatch.setenv("TOPLAYICI_CONFIG", '{"tomtom_gunluk_limit": 2000, "karo_gunluk_limit": 45000}')
    cfg = bulut.ayarlar()
    assert cfg["tomtom_gunluk_limit"] == 20000 // 31
    assert cfg["karo_gunluk_limit"] == 200000 // 31
    assert cfg["tomtom_gunluk_limit"] * 31 <= 20000 and cfg["karo_gunluk_limit"] * 31 <= 200000


def test_hata_raporu(tmp_path, monkeypatch):
    cikti = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(cikti))
    assert not bulut.hata_raporu({"hat": 2}, 3)
    assert bulut.hata_raporu({"hat": 2, "eshot": 1}, 3)
    yazilan = cikti.read_text(encoding="utf-8")
    assert "yazma_hatasi=2\nhata_esigi_asildi=false" in yazilan
    assert "yazma_hatasi=3\nhata_esigi_asildi=true" in yazilan


def test_yogun_oran_sinirlar_ve_artis():
    cfg = C.VARSAYILAN
    oranlar = [yogun_gun_orani(t(s, d), cfg) for s in range(6, 24) for d in (0, 30)]
    assert oranlar[0] == 0 and oranlar == sorted(oranlar) and oranlar[-1] < 1
    assert yogun_gun_orani(t(3), cfg) == 1.0
    sabah = yogun_gun_orani(t(9), cfg) - yogun_gun_orani(t(8), cfg)
    ogle = yogun_gun_orani(t(13), cfg) - yogun_gun_orani(t(12), cfg)
    assert round(sabah / ogle, 6) == 3
    assert yogun_gun_orani(t(15), CFG) == gun_orani(t(15), CFG)


def test_gece_sorgulari_gunduzu_kapatmaz():
    cfg = C.VARSAYILAN
    hazir = [{}] * 14
    gece = profil.gece_sorgu_sayisi(cfg, hazir, t(6).date())
    assert gece == 6 * 22
    kullanilan, sabah_turu, turlar = gece, 0, {"araba": 0, "otobus": 0}
    for dk in range(6 * 60, 24 * 60, 5):
        an = t(dk // 60, dk % 60)
        izinli = [(ad, n) for ad, n, aralik in (("araba", 8, 15), ("otobus", 14, 20))
                  if dk % aralik == 0 and tomtom_izni(kullanilan, 645, gece, an, cfg, aralik)]
        for ad, n in izinli:
            kullanilan += n
            turlar[ad] += 1
            sabah_turu += 7 <= an.hour < 10
    assert sabah_turu >= 9
    assert min(turlar.values()) >= 10
    assert 600 <= kullanilan <= 645 + 22
