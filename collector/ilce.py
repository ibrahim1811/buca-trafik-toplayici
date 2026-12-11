import numpy as np

from collector.karo import KAPALI, YOK

ILCELER = {
    "Konak": (38.395, 38.440, 27.110, 27.165),
    "Karabağlar": (38.350, 38.395, 27.090, 27.160),
    "Buca": (38.340, 38.410, 27.160, 27.260),
    "Bornova": (38.440, 38.500, 27.190, 27.280),
    "Bayraklı": (38.440, 38.485, 27.150, 27.190),
    "Karşıyaka": (38.440, 38.500, 27.060, 27.150),
    "Çiğli": (38.480, 38.540, 26.960, 27.090),
    "Gaziemir": (38.300, 38.350, 27.120, 27.180),
    "Balçova": (38.380, 38.400, 27.030, 27.090),
    "Narlıdere": (38.380, 38.410, 26.960, 27.030),
    "Güzelbahçe": (38.350, 38.390, 26.860, 26.960),
    "Menemen": (38.570, 38.640, 27.030, 27.110),
    "Torbalı": (38.130, 38.190, 27.330, 27.400),
    "Kemalpaşa": (38.400, 38.450, 27.390, 27.460),
}
ORAN_UST = 1.0


def doldur(g: np.ndarray, n: int) -> np.ndarray:
    if len(g) >= n:
        return g[:n]
    return np.concatenate([g, np.full(n - len(g), YOK, dtype=np.uint8)])


def serbest_guncelle(eski: np.ndarray | None, goruntuler: list[np.ndarray], n: int) -> np.ndarray:
    eski = np.zeros(n, dtype=np.float32) if eski is None else np.concatenate([eski, np.zeros(max(0, n - len(eski)), dtype=np.float32)])[:n]
    if not goruntuler:
        return eski
    m = np.stack([doldur(g, n) for g in goruntuler]).astype(np.float32)
    m[m >= KAPALI] = np.nan
    gecerli = ~np.all(np.isnan(m), axis=0)
    yeni = np.zeros(n, dtype=np.float32)
    yeni[gecerli] = np.nanpercentile(m[:, gecerli], 90, axis=0)
    sonuc = eski.copy()
    ilk = gecerli & (eski <= 0)
    kayan = gecerli & (eski > 0)
    sonuc[ilk] = yeni[ilk]
    sonuc[kayan] = 0.8 * eski[kayan] + 0.2 * yeni[kayan]
    return sonuc


def ozet(goruntuler: dict[str, np.ndarray], serbest: np.ndarray, enlem: np.ndarray, boylam: np.ndarray) -> dict:
    n = len(enlem)
    maskeler = {ad: (enlem >= g) & (enlem < k) & (boylam >= b) & (boylam < d) for ad, (g, k, b, d) in ILCELER.items()}
    sonuc: dict = {}
    for hhmm, g in sorted(goruntuler.items()):
        g = doldur(g, n).astype(np.float32)
        gecerli = (g < KAPALI) & (serbest > 0)
        for ad, m in maskeler.items():
            s = m & gecerli
            if not s.any():
                continue
            hiz = float(g[s].mean())
            oran = min(ORAN_UST, hiz / float(serbest[s].mean()))
            sonuc.setdefault(ad, {})[f"{hhmm[:2]}:{hhmm[2:]}"] = {"hiz": round(hiz, 1), "oran": round(oran, 3), "n": int(s.sum())}
    return sonuc
