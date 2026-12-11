import gzip
import json
import sys

import hat_gece
from tests.test_hat_tablo import HY, _kayitlar


class SahteY:
    def __init__(self):
        self.yazilan = {}

    def belge_yaz(self, kol, id_, doc):
        self.yazilan[(kol, id_)] = doc


def test_hat_gece(tmp_path, monkeypatch):
    y, yuklenen = SahteY(), []
    turlar = [{"hatlar": {"9": {"t": 0, "o": []}}}]
    monkeypatch.setattr(hat_gece, "ayarlar", lambda: {"saat_dilimi": "Europe/Istanbul", "konumlar": {}})
    monkeypatch.setattr(hat_gece, "Yukleyici", lambda c: y)
    monkeypatch.setattr(hat_gece, "KLASOR", tmp_path)
    monkeypatch.setattr(hat_gece.eshot_genel, "gunu_yukle", lambda k, t: turlar)
    monkeypatch.setattr(hat_gece.eshot_genel, "konum_kayitlari", lambda t, tz: _kayitlar())
    monkeypatch.setattr(hat_gece.eshot_genel, "tum_hatlar", lambda: ["9"])
    monkeypatch.setattr(hat_gece.eshot, "statik_indir", lambda *a, **k: None)
    monkeypatch.setattr(hat_gece.otobus, "hazirla", lambda c: [HY])
    monkeypatch.setattr(hat_gece.arsiv, "indir", lambda *a, **k: False)
    monkeypatch.setattr(hat_gece.arsiv, "yukle", lambda tag, dosyalar, repo=None: yuklenen.append((tag, dosyalar)))
    monkeypatch.setattr(sys, "argv", ["hat_gece.py", "--tarih", "2026-12-11"])
    assert hat_gece.main() == 0
    assert y.yazilan[("trafik_hat", "9_gidis")]["aralik"]["hi_08"] > 1000
    tag, dosyalar = yuklenen[0]
    assert tag == "hat-guncel" and "9_gidis" in json.loads(gzip.decompress(dosyalar[0].read_bytes()))
