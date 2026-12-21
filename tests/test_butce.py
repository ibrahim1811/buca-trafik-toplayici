from datetime import datetime

import bulut
from collector.zamanlama import butce_izni, gun_orani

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
