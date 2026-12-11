from . import hesap
from .otobus import eslestirici

MAKS_YURUME_M = 250
YURUME_HIZI = 1.2
VARSAYILAN_BEKLEME_SN = 600
EN_FAZLA_SECENEK = 5


def _bacak(k: dict, i: int, j: int) -> dict:
    b, n = k["duraklar"][i], k["duraklar"][j]
    return {"hat": k["hat"], "yon": k["yon"], "ad": k.get("ad"), "binis": b, "inis": n,
            "durak": j - i, "sure_sn": n["su_an"] - b["su_an"]}


def _mesafe(a: dict, b: dict) -> float | None:
    if a.get("enlem") is None or b.get("enlem") is None:
        return 0.0 if a["id"] == b["id"] else None
    return hesap.haversine_m(a["enlem"], a["boylam"], b["enlem"], b["boylam"])


def secenekler(kayitlar: list[dict], binis, inis, maks_yurume_m: float = MAKS_YURUME_M) -> list[dict]:
    bin_mi, in_mi = eslestirici(kayitlar, binis), eslestirici(kayitlar, inis)
    sonuc = []
    for x in kayitlar:
        xd = x.get("duraklar") or []
        for i, a in enumerate(xd):
            if not bin_mi(a):
                continue
            for j in range(i + 1, len(xd)):
                if in_mi(xd[j]):
                    bacak = _bacak(x, i, j)
                    sonuc.append({"bacaklar": [bacak], "yurume_m": 0, "bekleme_sn": 0, "bekleme_canli": False,
                                  "toplam_sn": bacak["sure_sn"]})
                    break
            for y in kayitlar:
                if y["hat"] == x["hat"]:
                    continue
                yd = y.get("duraklar") or []
                hedefler = [q for q, d in enumerate(yd) if in_mi(d)]
                if not hedefler:
                    continue
                en_iyi = None
                for t1 in range(i + 1, len(xd)):
                    for t2, d2 in enumerate(yd):
                        son = next((q for q in hedefler if q > t2), None)
                        if son is None:
                            continue
                        uzaklik = _mesafe(xd[t1], d2)
                        if uzaklik is None or uzaklik > maks_yurume_m:
                            continue
                        b1, b2 = _bacak(x, i, t1), _bacak(y, t2, son)
                        yurume = round(uzaklik)
                        toplam = b1["sure_sn"] + round(yurume / YURUME_HIZI) + VARSAYILAN_BEKLEME_SN + b2["sure_sn"]
                        if en_iyi is None or toplam < en_iyi["toplam_sn"]:
                            en_iyi = {"bacaklar": [b1, b2], "yurume_m": yurume, "bekleme_sn": VARSAYILAN_BEKLEME_SN,
                                      "bekleme_canli": False, "toplam_sn": toplam}
                if en_iyi:
                    sonuc.append(en_iyi)
    sonuc.sort(key=lambda s: s["toplam_sn"])
    gorulen, tekil = set(), []
    for s in sonuc:
        anahtar = tuple((b["hat"], b["yon"], b["binis"]["id"], b["inis"]["id"]) for b in s["bacaklar"])
        if anahtar not in gorulen:
            gorulen.add(anahtar)
            tekil.append(s)
    return tekil[:EN_FAZLA_SECENEK]


def canli_bekleme(y: dict, t2: int, varis_sn: float, yaklasanlar: list[dict]) -> int | None:
    yd = y["duraklar"]
    gelisler = []
    for o in yaklasanlar:
        if str(o.get("hat")) != str(y["hat"]) or o.get("kalan_durak") is None:
            continue
        idx = t2 - int(o["kalan_durak"])
        if idx < 0:
            continue
        gelis = yd[t2]["su_an"] - yd[idx]["su_an"]
        if gelis >= varis_sn:
            gelisler.append(gelis)
    return round(min(gelisler) - varis_sn) if gelisler else None


def canli_uygula(secenek: dict, kayitlar: list[dict], yaklasanlar: list[dict]) -> dict:
    if len(secenek["bacaklar"]) != 2:
        return secenek
    b1, b2 = secenek["bacaklar"]
    y = next(k for k in kayitlar if k["hat"] == b2["hat"] and k["yon"] == b2["yon"])
    t2 = next(q for q, d in enumerate(y["duraklar"]) if d["id"] == b2["binis"]["id"])
    varis = b1["sure_sn"] + round(secenek["yurume_m"] / YURUME_HIZI)
    bekleme = canli_bekleme(y, t2, varis, yaklasanlar)
    if bekleme is None:
        return secenek
    return {**secenek, "bekleme_sn": bekleme, "bekleme_canli": True,
            "toplam_sn": varis + bekleme + b2["sure_sn"]}
