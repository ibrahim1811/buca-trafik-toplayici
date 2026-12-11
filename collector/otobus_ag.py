import gzip
import heapq
import json
import statistics
from datetime import datetime

import numpy as np
from scipy.spatial import cKDTree

from collector import arsiv
from collector import config as C
from collector.ag import BOYLAM_M, ENLEM_M
from collector.kalibrasyon import kova

YURUME_MS = 1.2
YURUME_KATSAYI = 1.3
UC_YURUME_M = 600
AKTARMA_M = 250
MAKS_BINIS = 3
VARSAYILAN_BEKLEME_SN = 600
VARSAYILAN_HIZ_MS = 18 / 3.6
SECENEK = 3
KLASOR = C.KOK / "data" / "hat_gece"


def _yurume_sn(m: float) -> float:
    return m * YURUME_KATSAYI / YURUME_MS


class Yapi:
    def __init__(self, hatlar: dict):
        self.hy = []
        self.durak: dict[int, dict] = {}
        self.duraktaki: dict[int, list[tuple[int, int]]] = {}
        for hid, h in sorted(hatlar.items()):
            d = h.get("duraklar") or []
            if len(d) < 2:
                continue
            i = len(self.hy)
            self.hy.append({"id": hid, "hat": h["hat"], "yon": h["yon"], "duraklar": d,
                            "aralik": h.get("aralik") or {}, "bolum": h.get("bolum") or {}})
            for p, x in enumerate(d):
                self.durak.setdefault(x["id"], x)
                if p < len(d) - 1:
                    self.duraktaki.setdefault(x["id"], []).append((i, p))
        self.idler = list(self.durak)
        self.agac = cKDTree(np.array([[self.durak[k]["enlem"] * ENLEM_M, self.durak[k]["boylam"] * BOYLAM_M] for k in self.idler]).reshape(-1, 2))

    def yakin(self, enlem: float, boylam: float, m: float) -> list[tuple[int, float]]:
        if not self.idler:
            return []
        xy = np.array([enlem * ENLEM_M, boylam * BOYLAM_M])
        sonuc = []
        for i in self.agac.query_ball_point(xy, m):
            d = self.durak[self.idler[i]]
            sonuc.append((self.idler[i], float(np.hypot(d["enlem"] * ENLEM_M - xy[0], d["boylam"] * BOYLAM_M - xy[1]))))
        return sonuc

    def bekleme(self, i: int, k: str) -> float:
        a = self.hy[i]["aralik"]
        if a.get(k):
            return a[k] / 2
        degerler = [v for v in a.values() if v]
        return statistics.median(degerler) / 2 if degerler else VARSAYILAN_BEKLEME_SN

    def bolum(self, i: int, p: int, k: str) -> float:
        h = self.hy[i]
        b = h["bolum"].get(k)
        if b and p < len(b) and b[p]:
            return b[p]
        diger = [v[p] for v in h["bolum"].values() if p < len(v) and v[p]]
        if diger:
            return statistics.median(diger)
        return max(30.0, (h["duraklar"][p + 1]["m"] - h["duraklar"][p]["m"]) / VARSAYILAN_HIZ_MS)


def kur(hatlar: dict) -> Yapi:
    return Yapi(hatlar)


def rota(y: Yapi, bas: tuple, bit: tuple, an: datetime, adet: int = SECENEK) -> list[dict]:
    k = kova(an)
    hedef = dict(y.yakin(*bit, UC_YURUME_M))
    if not hedef:
        return []
    maliyet: dict = {}
    onceki: dict = {}
    yigin: list = []

    def it(ys, yc, kaynak, adim):
        if yc < maliyet.get(ys, float("inf")):
            maliyet[ys], onceki[ys] = yc, (kaynak, adim)
            heapq.heappush(yigin, (yc, ys))

    for d, m in y.yakin(*bas, UC_YURUME_M):
        it(("D", d, 0, "bas"), _yurume_sn(m), None, ("bas", m))
    bitisler = []
    while yigin:
        c, s = heapq.heappop(yigin)
        if c > maliyet[s]:
            continue
        if s[0] == "D":
            _, d, n, gelis = s
            if d in hedef and n > 0:
                bitisler.append((c + _yurume_sn(hedef[d]), s))
            if n < MAKS_BINIS:
                for i, p in y.duraktaki.get(d, []):
                    w = y.bekleme(i, k)
                    it(("B", i, p, n + 1), c + w, s, ("bin", w))
            if gelis == "in":
                d0 = y.durak[d]
                for d2, m in y.yakin(d0["enlem"], d0["boylam"], AKTARMA_M):
                    if d2 != d:
                        it(("D", d2, n, "yuru"), c + _yurume_sn(m), s, ("yuru", m))
        else:
            _, i, p, n = s
            duraklar = y.hy[i]["duraklar"]
            if p + 1 < len(duraklar):
                sn = y.bolum(i, p, k)
                it(("B", i, p + 1, n), c + sn, s, ("sur", sn))
            it(("D", duraklar[p]["id"], n, "in"), c, s, ("in", 0))
    return _secenekler(y, sorted(bitisler, key=lambda x: x[0]), onceki, hedef, adet)


def _durak(d: dict) -> dict:
    return {"id": d["id"], "ad": d["ad"], "enlem": d["enlem"], "boylam": d["boylam"]}


def _secenekler(y: Yapi, bitisler: list, onceki: dict, hedef: dict, adet: int) -> list[dict]:
    sonuc, gorulen = [], set()
    for toplam, son in bitisler:
        yol, s = [], son
        while s is not None:
            yol.append((s, onceki[s][1]))
            s = onceki[s][0]
        yol.reverse()
        bacaklar, yurume_m, bekleme = [], 0.0, 0.0
        for s, (tur, deger) in yol:
            if tur in ("bas", "yuru"):
                yurume_m += deger
            elif tur == "bin":
                h = y.hy[s[1]]
                bekleme += deger
                bacaklar.append({"hat": h["hat"], "yon": h["yon"], "binis": _durak(h["duraklar"][s[2]]), "sure_sn": 0.0, "durak_sayisi": 0})
            elif tur == "sur":
                bacaklar[-1]["sure_sn"] += deger
                bacaklar[-1]["durak_sayisi"] += 1
            elif tur == "in":
                bacaklar[-1]["inis"] = _durak(y.durak[s[1]])
        bacaklar = [b for b in bacaklar if b["durak_sayisi"] > 0 and "inis" in b]
        imza = tuple((b["hat"], b["yon"]) for b in bacaklar)
        if not bacaklar or imza in gorulen:
            continue
        gorulen.add(imza)
        yurume_m += hedef[son[1]]
        for b in bacaklar:
            b["sure_sn"] = round(b["sure_sn"])
        sonuc.append({"bacaklar": bacaklar, "yurume_m": round(yurume_m), "yurume_sn": round(_yurume_sn(yurume_m)),
                      "bekleme_sn": round(bekleme), "sure_sn": round(toplam), "aktarma": len(bacaklar) - 1})
        if len(sonuc) >= adet:
            break
    return sonuc


def yukle(guncelle: bool = False) -> Yapi:
    KLASOR.mkdir(parents=True, exist_ok=True)
    dosya = KLASOR / "hatlar.json.gz"
    if guncelle or not dosya.exists():
        arsiv.indir("hat-guncel", "hatlar.json.gz", KLASOR)
    return kur(json.loads(gzip.decompress(dosya.read_bytes())) if dosya.exists() else {})


def yazdir(cfg: dict, bas: tuple, bit: tuple, an: datetime) -> None:
    secenekler = rota(yukle(), bas, bit, an)
    if not secenekler:
        print("🚌 Otobüs seçeneği bulunamadı (600 m içinde durak yok ya da hat tablosu henüz boş).")
        return
    print(f"🚌 Otobüs ({an:%H:%M}, kapıdan kapıya):")
    for s in secenekler:
        yol = " → ".join(f"{b['hat']} {b['binis']['ad']}→{b['inis']['ad']}" for b in s["bacaklar"])
        print(f"  {round(s['sure_sn'] / 60):>3} dk  {yol}  (bekleme {round(s['bekleme_sn'] / 60)} dk, yürüme {s['yurume_m']} m)")
