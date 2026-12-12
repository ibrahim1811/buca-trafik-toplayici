# ESHOT konumlarından otobüslerin bölüm geçiş sürelerini ölçer, TomTom tahminine oranlayıp çarpan öğrenir.
import math
import statistics
from collections import defaultdict
from datetime import datetime

import numpy as np

from . import config as C
from . import otobus

ESLESME_M = 60
GERI_TOLERANS_M = 60
MAKS_ARALIK_SN = 210
MIN_SEFER_M = 800
ORAN_SINIR = (0.4, 3.0)
GECMIS_AGIRLIK = 40
GUNLUK_AGIRLIK = 10
MIN_ORNEK = 3
GENEL_MIN_ORNEK = 30
SONUM_ORNEK = 5
MAKS_HIZ_MS = 20
SURUM = 2  # 1: donmuş otobüs konumları karışmış ölçümler


def kova(an: datetime) -> str:
    return f"{'hs' if an.weekday() >= 5 else 'hi'}_{an.hour:02d}"


class Izdusum:
    def __init__(self, hy: dict):
        p = np.array(hy["noktalar"], dtype=float)
        self.enlem0 = math.radians(p[:, 0].mean())
        self.xy = self._xy(p[:, 0], p[:, 1])
        seg = np.hypot(*np.diff(self.xy, axis=0).T)
        self.km = np.concatenate([[0.0], np.cumsum(seg)])

    def _xy(self, enlem, boylam):
        r = 6_371_000
        return np.stack([np.radians(boylam) * math.cos(self.enlem0) * r, np.radians(enlem) * r], axis=-1)

    def konum(self, enlem: float, boylam: float) -> tuple[float, float]:
        q = self._xy(np.array([enlem]), np.array([boylam]))[0]
        a, b = self.xy[:-1], self.xy[1:]
        ab = b - a
        uzunluk2 = (ab ** 2).sum(axis=1)
        t = np.clip(((q - a) * ab).sum(axis=1) / np.where(uzunluk2 == 0, 1, uzunluk2), 0, 1)
        izd = a + ab * t[:, None]
        mesafe = np.hypot(*(izd - q).T)
        i = int(mesafe.argmin())
        return float(self.km[i] + t[i] * math.sqrt(uzunluk2[i])), float(mesafe[i])


def _ts(s: str) -> float:
    return datetime.fromisoformat(s).timestamp()


def seferler(gozlemler: list[tuple[float, float]]) -> list[list[tuple[float, float]]]:
    """(zaman, güzergah_m) dizisini güzergah boyunca ileri giden kesintisiz parçalara böler."""
    parcalar, parca = [], []
    for t, s in gozlemler:
        if parca and (t - parca[-1][0] > MAKS_ARALIK_SN or s < parca[-1][1] - GERI_TOLERANS_M
                      or s - parca[-1][1] > MAKS_HIZ_MS * max(t - parca[-1][0], 1)):
            parcalar.append(parca)
            parca = []
        if parca and s < parca[-1][1]:
            s = parca[-1][1]
        parca.append((t, s))
    parcalar.append(parca)
    return [p for p in parcalar if len(p) >= 3 and p[-1][1] - p[0][1] >= MIN_SEFER_M]


def gecis_zamani(sefer: list[tuple[float, float]], x: float) -> float | None:
    for (t0, s0), (t1, s1) in zip(sefer, sefer[1:]):
        if s0 <= x < s1:
            return t0 + (x - s0) / (s1 - s0) * (t1 - t0)
    return None


def bolum_olcumleri(hy: dict, izd: Izdusum, konum_kayitlari: list[dict]) -> list[dict]:
    """Bir hat-yön için gün boyunca ölçülen bölüm geçişleri."""
    izler: dict = defaultdict(list)
    for k in konum_kayitlari:
        if k.get("hat") != hy["hat"] or "otobusler" not in k:
            continue
        t = _ts(k["ts"])
        for b in k["otobusler"]:
            s, mesafe = izd.konum(b["enlem"], b["boylam"])
            if mesafe <= ESLESME_M:
                izler[b["otobus_id"]].append((t, s))
    sinirlar = hy["bolum_sinirlari"]
    olcumler = []
    for otobus_id, iz in izler.items():
        iz.sort()
        for sefer in seferler(iz):
            for i in range(len(sinirlar) - 1):
                t0, t1 = gecis_zamani(sefer, sinirlar[i]), gecis_zamani(sefer, sinirlar[i + 1])
                if t0 is not None and t1 is not None and t1 > t0:
                    olcumler.append({"otobus_id": otobus_id, "bolum": i, "bas": t0, "sure_sn": t1 - t0})
    return olcumler


def _model_bolum_sn(kayit: dict, bolum: int) -> float | None:
    for b in kayit.get("bolumler") or []:
        if b["bolum"] == bolum:
            return b["yol_sn"] + b["durak"] * otobus.DURAK_KAYBI_SN * kayit["durma_olasiligi"]
    return None


def ornekler(hazir: list[dict], konum_kayitlari: list[dict], hat_kayitlari: list[dict], cfg: dict) -> dict:
    """{hy_id: {kova: {bolum: [oran, ...]}}} — oran = gerçek süre / TomTom tahmini."""
    model: dict = defaultdict(list)
    for k in hat_kayitlari:
        if "bolumler" in k:
            model[k["id"]].append((_ts(k["ts"]), k))
    sonuc: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    tz = C.tz(cfg)
    for hy in hazir:
        kayitlar = sorted(model.get(hy["id"], []), key=lambda x: x[0])
        if not kayitlar:
            continue
        zamanlar = [t for t, _ in kayitlar]
        for o in bolum_olcumleri(hy, Izdusum(hy), konum_kayitlari):
            j = min(range(len(zamanlar)), key=lambda i: abs(zamanlar[i] - o["bas"]))
            if abs(zamanlar[j] - o["bas"]) > 20 * 60:
                continue
            tahmin = _model_bolum_sn(kayitlar[j][1], o["bolum"])
            if not tahmin:
                continue
            oran = o["sure_sn"] / tahmin
            if ORAN_SINIR[0] <= oran <= ORAN_SINIR[1]:
                an = datetime.fromtimestamp(o["bas"], tz)
                sonuc[hy["id"]][kova(an)][str(o["bolum"])].append(oran)
    return sonuc


def guncelle(mevcut: dict | None, hy: dict, kova_ornekleri: dict, tarih: str | None = None) -> dict:
    doc = mevcut or {}
    if doc.get("bolum_sinirlari") != hy["bolum_sinirlari"] or doc.get("surum") != SURUM:
        doc = {"surum": SURUM, "bolum_sinirlari": hy["bolum_sinirlari"], "kovalar": {}}
    if tarih:
        if tarih in doc.get("tarihler", []):
            return doc
        doc["tarihler"] = (doc.get("tarihler", []) + [tarih])[-60:]
    kovalar = doc.setdefault("kovalar", {})
    genel = defaultdict(list)
    for kv, bolumler in kova_ornekleri.items():
        for bolum, oranlar in bolumler.items():
            genel[bolum].extend(oranlar)
            _birlestir(kovalar.setdefault(kv, {}), bolum, oranlar)
    for bolum, oranlar in genel.items():
        _birlestir(kovalar.setdefault("genel", {}), bolum, oranlar)
    doc["guncelleme"] = C.iso(C.simdi())
    return doc


def _birlestir(kv: dict, bolum: str, oranlar: list[float]):
    m = statistics.median(oranlar)
    eski = kv.get(bolum, {"f": 1.0, "n": 0})
    w_eski = min(eski["n"], GECMIS_AGIRLIK)
    w_yeni = min(len(oranlar), GUNLUK_AGIRLIK)
    f = (eski["f"] * w_eski + m * w_yeni) / (w_eski + w_yeni)
    kv[bolum] = {"f": round(f, 3), "n": eski["n"] + len(oranlar)}


def ortak_tamamla(kalibrasyonlar: dict, hy_idleri: list[str], maks_bolum: int = 30) -> tuple[dict, list[str]]:
    toplam: dict = defaultdict(lambda: [0.0, 0])
    for doc in kalibrasyonlar.values():
        for kv, bolumler in (doc or {}).get("kovalar", {}).items():
            for v in bolumler.values():
                if v.get("n", 0) >= MIN_ORNEK:
                    toplam[kv][0] += v["f"] * v["n"]
                    toplam[kv][1] += v["n"]
    eksik = [h for h in hy_idleri if not kalibrasyonlar.get(h)]
    if not toplam or not eksik:
        return kalibrasyonlar, []
    ortak = {"ortak": True, "kovalar": {kv: {str(b): {"f": round(f / n, 3), "n": n} for b in range(maks_bolum)}
                                        for kv, (f, n) in toplam.items() if n}}
    return {**kalibrasyonlar, **{h: ortak for h in eksik}}, eksik


def hareket_ozeti(hat: str, konum_kayitlari: list[dict]) -> tuple[int, int]:
    izler: dict = defaultdict(set)
    for k in konum_kayitlari:
        if k.get("hat") == hat:
            for b in k.get("otobusler", []):
                izler[b["otobus_id"]].add((round(b["enlem"], 4), round(b["boylam"], 4)))
    return len(izler), sum(1 for v in izler.values() if len(v) > 3)


def carpan(doc: dict | None, bolum: int, an: datetime) -> tuple[float, int]:
    if not doc:
        return 1.0, 0
    kovalar = doc.get("kovalar", {})
    b = str(bolum)
    asil = kova(an)
    diger = ("hi" if asil.startswith("hs") else "hs") + asil[2:]
    komsular = [f"{asil[:2]}_{(an.hour + d) % 24:02d}" for d in (-1, 1)]
    for anahtar in [asil, diger, *komsular, "genel"]:
        v = kovalar.get(anahtar, {}).get(b)
        if v and v["n"] >= (GENEL_MIN_ORNEK if anahtar == "genel" else MIN_ORNEK):
            return round(1 + (v["f"] - 1) * v["n"] / (v["n"] + SONUM_ORNEK), 3), v["n"]
    return 1.0, 0
