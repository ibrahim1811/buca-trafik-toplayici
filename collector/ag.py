import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SINIF = {"motorway": 0, "trunk": 1, "primary": 2, "secondary": 3, "tertiary": 4, "unclassified": 5,
         "residential": 6, "living_street": 7, "motorway_link": 0, "trunk_link": 1, "primary_link": 2,
         "secondary_link": 3, "tertiary_link": 4}
VARSAYILAN_HIZ = {0: 110, 1: 90, 2: 70, 3: 60, 4: 50, 5: 40, 6: 30, 7: 20}
NOKTA_M = 10.0
ENLEM_M = 110540.0
BOYLAM_M = 111320.0 * math.cos(math.radians(38.4))


@dataclass
class Ag:
    dugum_osm: np.ndarray
    dugum_enlem: np.ndarray
    dugum_boylam: np.ndarray
    kenar_u: np.ndarray
    kenar_v: np.ndarray
    uzunluk: np.ndarray
    maxspeed: np.ndarray
    sinif: np.ndarray
    ad: np.ndarray
    tek_yon: np.ndarray
    adlar: list
    nokta_kenar: np.ndarray
    nokta_enlem: np.ndarray
    nokta_boylam: np.ndarray
    _csr: tuple | None = field(default=None, repr=False)

    def csr(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        if self._csr is None:
            iki = ~self.tek_yon
            kaynak = np.concatenate([self.kenar_u, self.kenar_v[iki]])
            hedef = np.concatenate([self.kenar_v, self.kenar_u[iki]])
            kenar = np.concatenate([np.arange(len(self.kenar_u), dtype=np.int32), np.where(iki)[0].astype(np.int32)])
            sira = np.argsort(kaynak, kind="stable")
            ofs = np.zeros(len(self.dugum_enlem) + 1, dtype=np.int64)
            np.add.at(ofs, kaynak + 1, 1)
            self._csr = (np.cumsum(ofs), hedef[sira].astype(np.int32), kenar[sira])
        return self._csr


def mesafe_m(a1, b1, a2, b2):
    return np.hypot((np.asarray(a2) - a1) * ENLEM_M, (np.asarray(b2) - b1) * BOYLAM_M)


def _maxspeed(etiket: str | None, sinif: int) -> int:
    m = re.match(r"\s*(\d+)", etiket or "")
    return min(250, int(m.group(1))) if m else VARSAYILAN_HIZ[sinif]


def _tek_yon(t: dict) -> int:
    o = (t.get("oneway") or "").lower()
    if o == "-1":
        return -1
    if o in ("yes", "1", "true") or t.get("junction") in ("roundabout", "circular") or t.get("highway") == "motorway":
        return 1
    return 0


def kur(ogeler: list[dict]) -> Ag:
    konum = {o["id"]: (o["lat"], o["lon"]) for o in ogeler if o["type"] == "node"}
    yollar = [o for o in ogeler if o["type"] == "way" and o.get("tags", {}).get("highway") in SINIF]
    kullanim = Counter()
    for w in yollar:
        dugumler = [n for n in w["nodes"] if n in konum]
        kullanim.update(dugumler)
        kullanim[dugumler[0]] += 1
        kullanim[dugumler[-1]] += 1
    indeks: dict[int, int] = {}
    adlar, ad_indeks = [""], {"": 0}
    K = {k: [] for k in ("u", "v", "uz", "hiz", "sinif", "ad", "tek")}
    noktalar: list[tuple[int, float, float]] = []

    def dugum(n):
        if n not in indeks:
            indeks[n] = len(indeks)
        return indeks[n]

    for w in yollar:
        t = w["tags"]
        dugumler = [n for n in w["nodes"] if n in konum]
        yon = _tek_yon(t)
        if yon == -1:
            dugumler.reverse()
        sinif = SINIF[t["highway"]]
        hiz = _maxspeed(t.get("maxspeed"), sinif)
        ad = t.get("name") or t.get("ref") or ""
        if ad not in ad_indeks:
            ad_indeks[ad] = len(adlar)
            adlar.append(ad)
        parca = [dugumler[0]]
        for n in dugumler[1:]:
            parca.append(n)
            if kullanim[n] > 1 or n == dugumler[-1]:
                if len(parca) >= 2 and parca[0] != parca[-1]:
                    e = np.array([konum[p][0] for p in parca])
                    b = np.array([konum[p][1] for p in parca])
                    boylar = mesafe_m(e[:-1], b[:-1], e[1:], b[1:])
                    kid = len(K["u"])
                    for i, uz in enumerate(boylar):
                        adim = max(1, math.ceil(uz / NOKTA_M))
                        for s in range(adim):
                            f = s / adim
                            noktalar.append((kid, e[i] + (e[i + 1] - e[i]) * f, b[i] + (b[i + 1] - b[i]) * f))
                    noktalar.append((kid, e[-1], b[-1]))
                    K["u"].append(dugum(parca[0]))
                    K["v"].append(dugum(parca[-1]))
                    K["uz"].append(float(boylar.sum()))
                    K["hiz"].append(hiz)
                    K["sinif"].append(sinif)
                    K["ad"].append(ad_indeks[ad])
                    K["tek"].append(yon != 0)
                parca = [n]
    osm = np.zeros(len(indeks), dtype=np.int64)
    for n, i in indeks.items():
        osm[i] = n
    nk = np.array(noktalar, dtype=np.float64).reshape(-1, 3)
    return Ag(
        dugum_osm=osm,
        dugum_enlem=np.array([konum[n][0] for n in osm]),
        dugum_boylam=np.array([konum[n][1] for n in osm]),
        kenar_u=np.array(K["u"], dtype=np.int32), kenar_v=np.array(K["v"], dtype=np.int32),
        uzunluk=np.array(K["uz"], dtype=np.float32), maxspeed=np.array(K["hiz"], dtype=np.uint8),
        sinif=np.array(K["sinif"], dtype=np.uint8), ad=np.array(K["ad"], dtype=np.int32),
        tek_yon=np.array(K["tek"], dtype=bool), adlar=adlar,
        nokta_kenar=nk[:, 0].astype(np.int32), nokta_enlem=nk[:, 1], nokta_boylam=nk[:, 2],
    )


ALANLAR = ("dugum_osm", "dugum_enlem", "dugum_boylam", "kenar_u", "kenar_v", "uzunluk", "maxspeed", "sinif", "ad",
           "tek_yon", "nokta_kenar", "nokta_enlem", "nokta_boylam")


def kaydet(a: Ag, yol: Path) -> None:
    with open(yol, "wb") as f:
        np.savez_compressed(f, adlar=np.array(a.adlar, dtype=str), **{k: getattr(a, k) for k in ALANLAR})


def yukle(yol: Path) -> Ag:
    with np.load(yol) as d:
        return Ag(adlar=[str(x) for x in d["adlar"]], **{k: d[k] for k in ALANLAR})
