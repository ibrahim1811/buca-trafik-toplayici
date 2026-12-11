import zlib

import numpy as np
from scipy.spatial import cKDTree

from collector.ag import BOYLAM_M, ENLEM_M, Ag
from collector.karo import KAPALI

DILIM = 36
ILK_SAAT = 6
SINIF_KATSAYI = {0: 0.85, 1: 0.75, 2: 0.6, 3: 0.55, 4: 0.55, 5: 0.6, 6: 0.6, 7: 0.6}
YENI_AGIRLIK = 0.25


def dilim(hhmm: str) -> int | None:
    d = (int(hhmm[:2]) - ILK_SAAT) * 2 + int(hhmm[2:]) // 30
    return d if 0 <= d < DILIM else None


def _xy(enlem, boylam) -> np.ndarray:
    return np.column_stack([np.asarray(enlem) * ENLEM_M, np.asarray(boylam) * BOYLAM_M])


def eslestir(a: Ag, enlem: np.ndarray, boylam: np.ndarray, maks_m: float = 25) -> np.ndarray:
    agac = cKDTree(_xy(a.nokta_enlem, a.nokta_boylam))
    uzak, i = agac.query(_xy(enlem, boylam), distance_upper_bound=maks_m)
    sonuc = np.full(len(enlem), -1, dtype=np.int32)
    bulundu = np.isfinite(uzak)
    sonuc[bulundu] = a.nokta_kenar[i[bulundu]]
    return sonuc


def _kenar_ortalama(g: np.ndarray, eslesme: np.ndarray, n_kenar: int) -> np.ndarray:
    m = min(len(g), len(eslesme))
    g, e = g[:m], eslesme[:m]
    s = (e >= 0) & (g < KAPALI)
    toplam = np.bincount(e[s], weights=g[s].astype(np.float64), minlength=n_kenar)
    adet = np.bincount(e[s], minlength=n_kenar)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(adet > 0, toplam / np.maximum(adet, 1), np.nan)


def tablo_guncelle(tablo: np.ndarray, gun: int, goruntuler: dict[str, np.ndarray], eslesme: np.ndarray) -> np.ndarray:
    n = tablo.shape[0]
    gruplar: dict[int, list] = {}
    for hhmm, g in goruntuler.items():
        d = dilim(hhmm)
        if d is not None:
            gruplar.setdefault(d, []).append(_kenar_ortalama(g, eslesme, n))
    for d, liste in gruplar.items():
        m = np.stack(liste)
        gecerli = ~np.all(np.isnan(m), axis=0)
        if not gecerli.any():
            continue
        yeni = np.zeros(n)
        yeni[gecerli] = np.nanmean(m[:, gecerli], axis=0)
        eski = tablo[:, gun, d].astype(np.float64)
        sonuc = np.where(eski > 0, (1 - YENI_AGIRLIK) * eski + YENI_AGIRLIK * yeni, yeni)
        tablo[gecerli, gun, d] = np.clip(np.round(sonuc[gecerli]), 1, 253).astype(np.uint8)
    return tablo


def _ortalama(dizi: np.ndarray, eksen) -> np.ndarray:
    v = dizi.astype(np.float64)
    adet = (dizi > 0).sum(axis=eksen)
    return np.where(adet > 0, v.sum(axis=eksen) / np.maximum(adet, 1), 0)


def hiz_dizisi(tablo: np.ndarray, a: Ag, gun: int, d: int) -> np.ndarray:
    h = tablo[:, gun, d].astype(np.float32)
    for yedek in (_ortalama(tablo[:, gun, :], 1), _ortalama(tablo[:, :, d], 1), _ortalama(tablo.reshape(len(tablo), -1), 1)):
        h = np.where(h > 0, h, yedek)
    varsayilan = a.maxspeed.astype(np.float32) * np.array([SINIF_KATSAYI[int(s)] for s in range(8)], dtype=np.float32)[a.sinif]
    return np.where(h > 0, h, varsayilan).astype(np.float32)


def parcalar(tablo: np.ndarray, gun: int, boyut: int = 900_000) -> list[bytes]:
    veri = zlib.compress(np.ascontiguousarray(tablo[:, gun, :]).tobytes(), 9)
    return [veri[i:i + boyut] for i in range(0, len(veri), boyut)]


def kalibrasyon(ornekler: list[tuple[float, list[float]]], eski: np.ndarray | None) -> np.ndarray:
    if not ornekler:
        return np.ones(8, dtype=np.float32) if eski is None else eski.astype(np.float32)
    w = np.array([s for _, s in ornekler], dtype=np.float64)
    r = np.array([o for o, _ in ornekler], dtype=np.float64)
    payda = w.sum(axis=0)
    genel = float(np.median(r))
    yeni = np.where(payda > 0, (w * r[:, None]).sum(axis=0) / np.maximum(payda, 1e-9), genel)
    yeni = np.clip(yeni, 0.5, 3.0)
    return (yeni if eski is None else 0.8 * eski + 0.2 * yeni).astype(np.float32)
