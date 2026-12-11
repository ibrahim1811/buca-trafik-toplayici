import os
import subprocess
from pathlib import Path

VARSAYILAN_DEPO = "ibrahim1811/buca-trafik-toplayici"


class ArsivHatasi(Exception):
    pass


def _depo(repo: str | None) -> str:
    return repo or os.environ.get("GITHUB_REPOSITORY") or VARSAYILAN_DEPO


def _gh(*arg: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["gh", *arg], capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError) as e:
        raise ArsivHatasi(f"gh çalıştırılamadı: {e}") from e


def _yok_mu(sonuc: subprocess.CompletedProcess) -> bool:
    return "release not found" in (sonuc.stderr or "").lower()


def var_mi(tag: str, repo: str | None = None) -> bool:
    s = _gh("release", "view", tag, "--repo", _depo(repo))
    if s.returncode == 0:
        return True
    if _yok_mu(s):
        return False
    raise ArsivHatasi(f"release view {tag}: {s.stderr.strip()[:200]}")


def yukle(tag: str, dosyalar: list[Path], repo: str | None = None) -> None:
    if not var_mi(tag, repo):
        s = _gh("release", "create", tag, "--repo", _depo(repo), "--title", tag, "--notes", "", "--latest=false")
        if s.returncode != 0 and "already exists" not in (s.stderr or ""):
            raise ArsivHatasi(f"release create {tag}: {s.stderr.strip()[:200]}")
    s = _gh("release", "upload", tag, *[str(d) for d in dosyalar], "--clobber", "--repo", _depo(repo))
    if s.returncode != 0:
        raise ArsivHatasi(f"release upload {tag}: {s.stderr.strip()[:200]}")


def indir(tag: str, desen: str, hedef: Path, repo: str | None = None) -> bool:
    s = _gh("release", "download", tag, "--pattern", desen, "--dir", str(hedef), "--clobber", "--repo", _depo(repo))
    if s.returncode == 0:
        return True
    if _yok_mu(s) or "no assets" in (s.stderr or "").lower():
        return False
    raise ArsivHatasi(f"release download {tag}: {s.stderr.strip()[:200]}")
