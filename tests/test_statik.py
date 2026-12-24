import os
import time

import pytest

from collector import eshot
from collector.http import BaglantiHatasi


class Yanit:
    def __init__(self, icerik):
        self.content = icerik

    def raise_for_status(self):
        pass


@pytest.fixture
def eski_kopya(tmp_path, monkeypatch):
    monkeypatch.setattr(eshot.C, "STATIK", tmp_path)
    for dosya in eshot.CSVLER.values():
        yol = tmp_path / dosya
        yol.write_bytes(b"eski")
        os.utime(yol, (time.time() - 8 * 86400,) * 2)
    return tmp_path


def icerikler(klasor):
    return {(klasor / d).read_bytes() for d in eshot.CSVLER.values()}


def test_site_cokunce_eski_kopya_kalir(eski_kopya, monkeypatch):
    def patla(*a, **k):
        raise BaglantiHatasi("certificate has expired")

    monkeypatch.setattr(eshot, "istek", patla)
    eshot.statik_indir(7)
    assert icerikler(eski_kopya) == {b"eski"}


def test_csv_olmayan_yanit_kopyayi_bozmaz(eski_kopya, monkeypatch):
    monkeypatch.setattr(eshot, "istek", lambda *a, **k: Yanit(b"<html>bakim</html>"))
    eshot.statik_indir(7)
    assert icerikler(eski_kopya) == {b"eski"}


def test_saglam_csv_yenilenir(eski_kopya, monkeypatch):
    monkeypatch.setattr(eshot, "istek", lambda *a, **k: Yanit(b"DURAK_ID;HAT_NO;X\n"))
    eshot.statik_indir(7)
    assert icerikler(eski_kopya) == {b"DURAK_ID;HAT_NO;X\n"}
