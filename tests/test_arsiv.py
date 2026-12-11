import subprocess
from pathlib import Path

import pytest

from collector import arsiv


class Calistir:
    def __init__(self, yanitlar):
        self.yanitlar, self.komutlar = list(yanitlar), []

    def __call__(self, komut, **kw):
        self.komutlar.append(komut[1:4])
        kod, hata = self.yanitlar.pop(0)
        return subprocess.CompletedProcess(komut, kod, "", hata)


def test_release_olustur(monkeypatch):
    c = Calistir([(1, "release not found"), (0, ""), (0, "")])
    monkeypatch.setattr(arsiv.subprocess, "run", c)
    arsiv.yukle("karo-2026-12-11", [Path("a.npz")], repo="r/r")
    assert [k[:2] for k in c.komutlar] == [["release", "view"], ["release", "create"], ["release", "upload"]]


def test_release_varsa_ekle(monkeypatch):
    c = Calistir([(0, ""), (0, "")])
    monkeypatch.setattr(arsiv.subprocess, "run", c)
    arsiv.yukle("t", [Path("a.npz")], repo="r/r")
    assert [k[1] for k in c.komutlar] == ["view", "upload"]


def test_indir_yok_ve_hata(monkeypatch):
    monkeypatch.setattr(arsiv.subprocess, "run", Calistir([(1, "release not found")]))
    assert arsiv.indir("t", "*", Path("."), repo="r/r") is False
    monkeypatch.setattr(arsiv.subprocess, "run", Calistir([(1, "HTTP 502")]))
    with pytest.raises(arsiv.ArsivHatasi):
        arsiv.indir("t", "*", Path("."), repo="r/r")


def test_yukleme_hatasi(monkeypatch):
    monkeypatch.setattr(arsiv.subprocess, "run", Calistir([(0, ""), (1, "boom")]))
    with pytest.raises(arsiv.ArsivHatasi):
        arsiv.yukle("t", [Path("a.npz")], repo="r/r")


def test_gh_yoksa_arsiv_hatasi(monkeypatch):
    def yok(*a, **k):
        raise FileNotFoundError("gh")
    monkeypatch.setattr(arsiv.subprocess, "run", yok)
    with pytest.raises(arsiv.ArsivHatasi):
        arsiv.indir("t", "*", Path("."), repo="r/r")


def test_gevsek_not_found_hata_sayilir(monkeypatch):
    monkeypatch.setattr(arsiv.subprocess, "run", Calistir([(1, "HTTP 502: upstream host not found")]))
    with pytest.raises(arsiv.ArsivHatasi):
        arsiv.var_mi("t", repo="r/r")
