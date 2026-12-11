import heapq
import math
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
from scipy.spatial import cKDTree

from collector import hiz
from collector.ag import BOYLAM_M, ENLEM_M, Ag

VMAX_MS = 130 / 3.6
TRAFIK_CEZA = 2.0
TZ = ZoneInfo("Europe/Istanbul")


class _Onbellek:
    def __init__(self, a: Ag, tablo: np.ndarray, katsayi: np.ndarray | None):
        self.a, self.tablo = a, tablo
        ofs, hedef, kenar = a.csr()
        self.ofs, self.hedef, self.kenar = ofs.tolist(), hedef.tolist(), kenar.tolist()
        self.uzunluk = a.uzunluk.astype(float).tolist()
        self.x = (a.dugum_boylam * BOYLAM_M).tolist()
        self.y = (a.dugum_enlem * ENLEM_M).tolist()
        cikis = np.diff(ofs) > 0
        self.aday = np.where(cikis)[0]
        self.agac = cKDTree(np.column_stack([a.dugum_enlem[cikis] * ENLEM_M, a.dugum_boylam[cikis] * BOYLAM_M]))
        self.katsayi = np.ones(8, dtype=np.float32) if katsayi is None else katsayi
        dolu = tablo.reshape(len(tablo), -1)
        varsayilan = a.maxspeed.astype(np.float32) * np.array([hiz.SINIF_KATSAYI[s] for s in range(8)], dtype=np.float32)[a.sinif]
        self.serbest = np.maximum(dolu.max(axis=1).astype(np.float32), varsayilan)
        en_hizli = max(float(self.serbest.max()) if len(self.serbest) else 0.0, float(tablo.max()) if tablo.size else 0.0, 130.0)
        self.vmax_ms = en_hizli / float(self.katsayi.min()) / 3.6
        self.serbest_sure = (a.uzunluk / (self.serbest / 3.6)).astype(float).tolist()
        self.hizlar: dict = {}

    def sureler(self, gun: int, d: int | None) -> list[float]:
        anahtar = (gun, d)
        if anahtar not in self.hizlar:
            h = self.serbest if d is None else hiz.hiz_dizisi(self.tablo, self.a, gun, d)
            h = np.maximum(h / self.katsayi[self.a.sinif], 3.0)
            self.hizlar[anahtar] = (self.a.uzunluk / (h / 3.6)).astype(float).tolist()
        return self.hizlar[anahtar]

    def dugum(self, enlem: float, boylam: float) -> int:
        return int(self.aday[self.agac.query([enlem * ENLEM_M, boylam * BOYLAM_M])[1]])


_ONBELLEK: dict = {}


def onbellek(a: Ag, tablo: np.ndarray, katsayi: np.ndarray | None = None) -> _Onbellek:
    anahtar = (id(a), id(tablo), None if katsayi is None else katsayi.tobytes())
    if anahtar not in _ONBELLEK:
        _ONBELLEK.clear()
        _ONBELLEK[anahtar] = _Onbellek(a, tablo, katsayi)
    return _ONBELLEK[anahtar]


def _etiket(yollar: list[tuple[str, float]]) -> str:
    toplam: dict[str, float] = {}
    for ad, m in yollar:
        if ad:
            toplam[ad] = toplam.get(ad, 0) + m
    en = sorted(toplam, key=toplam.get, reverse=True)[:2]
    return " + ".join(en) if en else "isimsiz yol"


def rota(a: Ag, tablo: np.ndarray, bas: tuple, bit: tuple, kalkis: datetime, amac: str = "hizli",
         katsayi: np.ndarray | None = None) -> dict | None:
    o = onbellek(a, tablo, katsayi)
    s, t = o.dugum(*bas), o.dugum(*bit)
    kalkis = kalkis.astimezone(TZ)
    gun0 = kalkis.weekday()
    sn0 = kalkis.hour * 3600 + kalkis.minute * 60 + kalkis.second
    tx, ty = o.x[t], o.y[t]
    kisa = amac == "kisa"
    hv = 1.0 if kisa else 1 / o.vmax_ms

    def h(n):
        return math.hypot(o.x[n] - tx, o.y[n] - ty) * hv

    g = {s: 0.0}
    zaman = {s: 0.0}
    onceki: dict = {}
    yigin = [(h(s), 0.0, s)]
    while yigin:
        _, gc, u = heapq.heappop(yigin)
        if u == t:
            break
        if gc > g[u]:
            continue
        an = sn0 + zaman[u]
        gun = (gun0 + int(an // 86400)) % 7
        saniye = an % 86400
        d = int(saniye // 1800) - hiz.ILK_SAAT * 2
        sureler = o.sureler(gun, d if 0 <= d < hiz.DILIM else None)
        for i in range(o.ofs[u], o.ofs[u + 1]):
            v, k = o.hedef[i], o.kenar[i]
            sure = sureler[k]
            if kisa:
                maliyet = o.uzunluk[k]
            elif amac == "az_trafik":
                maliyet = sure + TRAFIK_CEZA * max(0.0, sure - o.serbest_sure[k])
            else:
                maliyet = sure
            ng = gc + maliyet
            if ng < g.get(v, math.inf):
                g[v] = ng
                zaman[v] = zaman[u] + sure
                onceki[v] = (u, k)
                heapq.heappush(yigin, (ng + h(v), ng, v))
    if t not in zaman:
        return None
    kenarlar, dugumler, n = [], [t], t
    while n != s:
        n, k = onceki[n]
        kenarlar.append(k)
        dugumler.append(n)
    kenarlar.reverse()
    dugumler.reverse()
    sinif_sn = [0.0] * 8
    for u, v, k in zip(dugumler, dugumler[1:], kenarlar):
        sinif_sn[int(a.sinif[k])] += zaman[v] - zaman[u]
    yollar: list[tuple[str, float]] = []
    for k in kenarlar:
        ad = a.adlar[a.ad[k]]
        if yollar and yollar[-1][0] == ad:
            yollar[-1] = (ad, yollar[-1][1] + o.uzunluk[k])
        else:
            yollar.append((ad, o.uzunluk[k]))
    sure = zaman[t]
    return {
        "amac": amac,
        "kalkis": kalkis.isoformat(timespec="minutes"),
        "varis": (kalkis + timedelta(seconds=sure)).isoformat(timespec="minutes"),
        "sure_sn": round(sure),
        "mesafe_m": round(sum(o.uzunluk[k] for k in kenarlar)),
        "etiket": _etiket(yollar),
        "yollar": [{"ad": ad or "isimsiz yol", "m": round(m)} for ad, m in yollar],
        "sinif_sn": [round(x, 1) for x in sinif_sn],
        "kenarlar": kenarlar,
        "geometri": [[round(float(a.dugum_enlem[d]), 6), round(float(a.dugum_boylam[d]), 6)] for d in dugumler],
    }


def en_iyi_cikis(a: Ag, tablo: np.ndarray, bas: tuple, bit: tuple, gun: date, amac: str = "hizli",
                 katsayi: np.ndarray | None = None, adet: int = 3) -> dict:
    dilimler = []
    for d in range(hiz.DILIM):
        saat = time(hiz.ILK_SAAT + d // 2, (d % 2) * 30)
        r = rota(a, tablo, bas, bit, datetime.combine(gun, saat, TZ), amac, katsayi)
        if r:
            dilimler.append({"saat": saat.strftime("%H:%M"), "sure_sn": r["sure_sn"], "mesafe_m": r["mesafe_m"], "etiket": r["etiket"]})
    return {"dilimler": dilimler, "en_iyi": sorted(dilimler, key=lambda x: x["sure_sn"])[:adet]}
