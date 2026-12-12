import statistics
from collections import defaultdict
from datetime import datetime

from .kalibrasyon import ESLESME_M, Izdusum, _ts, kova

MAKS_BOSLUK_SN = 1200
GERI_TOLERANS_M = 80
MIN_SEFER_M = 800
MAKS_ARALIK_SN = 90 * 60
ESKI_AGIRLIK = 0.75


def _seferler(iz: list[tuple[float, float]]) -> list[list[tuple[float, float]]]:
    parcalar, parca = [], []
    for t, s in iz:
        if parca and (t - parca[-1][0] > MAKS_BOSLUK_SN or s < parca[-1][1] - GERI_TOLERANS_M):
            parcalar.append(parca)
            parca = []
        parca.append((t, max(s, parca[-1][1]) if parca else s))
    parcalar.append(parca)
    return [p for p in parcalar if len(p) >= 2 and p[-1][1] - p[0][1] >= MIN_SEFER_M]


def _gecis(sefer: list[tuple[float, float]], x: float) -> float | None:
    for (t0, s0), (t1, s1) in zip(sefer, sefer[1:]):
        if s1 > s0 and s0 <= x <= s1:
            return t0 + (x - s0) / (s1 - s0) * (t1 - t0)
    return None


def hesapla(hazir: list[dict], konum_kayitlari: list[dict]) -> dict:
    tz = datetime.fromisoformat(konum_kayitlari[0]["ts"]).tzinfo if konum_kayitlari else None
    hat_kayit = defaultdict(list)
    for k in konum_kayitlari:
        hat_kayit[k["hat"]].append(k)
    sonuc = {}
    for hy in hazir:
        kayitlar = hat_kayit.get(hy["hat"])
        if not kayitlar or len(hy["duraklar"]) < 2:
            continue
        izd = Izdusum(hy)
        izler = defaultdict(list)
        for k in kayitlar:
            t = _ts(k["ts"])
            for b in k["otobusler"]:
                s, mesafe = izd.konum(b["enlem"], b["boylam"])
                if mesafe <= ESLESME_M:
                    izler[b["otobus_id"]].append((t, s))
        xs = [d["konum_m"] for d in hy["duraklar"]]
        bolum = defaultdict(lambda: [[] for _ in range(len(xs) - 1)])
        orta = hy["uzunluk_m"] / 2
        gecisler = []
        for iz in izler.values():
            iz.sort()
            for sefer in _seferler(iz):
                zamanlar = [_gecis(sefer, x) for x in xs]
                for i in range(len(xs) - 1):
                    if zamanlar[i] is not None and zamanlar[i + 1] is not None and zamanlar[i + 1] > zamanlar[i]:
                        bolum[kova(datetime.fromtimestamp(zamanlar[i], tz))][i].append(round(zamanlar[i + 1] - zamanlar[i], 1))
                g = _gecis(sefer, orta)
                if g is not None:
                    gecisler.append(g)
        gecisler.sort()
        aralik = defaultdict(list)
        for t0, t1 in zip(gecisler, gecisler[1:]):
            if 0 < t1 - t0 <= MAKS_ARALIK_SN:
                aralik[kova(datetime.fromtimestamp(t1, tz))].append(round(t1 - t0, 1))
        if bolum or aralik:
            sonuc[hy["id"]] = {"bolum": dict(bolum), "aralik": dict(aralik)}
    return sonuc


def _karistir(eski: float | None, yeni: float | None) -> float | None:
    if yeni is None:
        return eski
    if eski is None:
        return round(yeni, 1)
    return round(ESKI_AGIRLIK * eski + (1 - ESKI_AGIRLIK) * yeni, 1)


def birlestir(eski: dict | None, hy: dict, yeni: dict, tarih: str) -> dict:
    if eski and tarih in eski.get("tarihler", []):
        return eski
    n = len(hy["duraklar"]) - 1
    ayni_duraklar = [d["id"] for d in (eski or {}).get("duraklar", [])] == [d["durak_id"] for d in hy["duraklar"]]
    doc = {
        "hat": hy["hat"], "yon": hy["yon"], "ad": hy.get("ad", ""),
        "duraklar": [{"id": d["durak_id"], "ad": d["ad"], "m": d["konum_m"], "enlem": d["enlem"], "boylam": d["boylam"]} for d in hy["duraklar"]],
        "aralik": dict((eski or {}).get("aralik", {})),
        "bolum": {k: list(v) for k, v in (eski or {}).get("bolum", {}).items() if ayni_duraklar and len(v) == n},
        "tarihler": ((eski or {}).get("tarihler", []) + [tarih])[-60:],
    }
    for k, v in yeni.get("aralik", {}).items():
        doc["aralik"][k] = _karistir(doc["aralik"].get(k), statistics.median(v))
    for k, v in yeni.get("bolum", {}).items():
        eski_b = doc["bolum"].get(k, [None] * n)
        doc["bolum"][k] = [_karistir(e, statistics.median(x) if x else None) for e, x in zip(eski_b, v)]
    return doc
