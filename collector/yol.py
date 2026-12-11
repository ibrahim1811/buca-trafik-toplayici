import hashlib
import math
from collections import defaultdict

from . import hesap

HUCRE_DERECE = 0.002
ADIM_M = 50
ESLESME_ESIGI = 0.6


def hucreler(noktalar: list) -> set[str]:
    sonuc = set()
    for (a0, b0), (a1, b1) in zip(noktalar, noktalar[1:] or noktalar):
        n = max(1, math.ceil(hesap.haversine_m(a0, b0, a1, b1) / ADIM_M))
        for i in range(n + 1):
            e, b = a0 + (a1 - a0) * i / n, b0 + (b1 - b0) * i / n
            sonuc.add(f"{round(e / HUCRE_DERECE)}:{round(b / HUCRE_DERECE)}")
    return sonuc


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a or b else 0.0


def eslestir(h: set[str], bilinen: dict[str, set | list]) -> str:
    en_iyi, skor = None, 0.0
    for yid, hb in bilinen.items():
        j = _jaccard(h, set(hb))
        if j > skor:
            en_iyi, skor = yid, j
    if en_iyi is not None and skor >= ESLESME_ESIGI:
        return en_iyi
    return hashlib.sha1("|".join(sorted(h)).encode()).hexdigest()[:10]


def etiket(talimatlar: list[dict], toplam_m: float) -> str:
    uzunluk = defaultdict(float)
    for t, sonraki in zip(talimatlar, talimatlar[1:] + [{"routeOffsetInMeters": toplam_m}]):
        if t.get("street"):
            uzunluk[t["street"]] += max(0, sonraki["routeOffsetInMeters"] - t["routeOffsetInMeters"])
    adlar = sorted(uzunluk, key=uzunluk.get, reverse=True)[:2]
    return " + ".join(adlar) if adlar else "isimsiz yol"


def araba_kayitlari(rota: dict, ts: str, alternatifler: list[dict], esikler: dict, yollar: dict) -> list[dict]:
    from .tomtom import rota_kaydi
    bilinen = yollar.setdefault(rota["id"], {})
    kayitlar = []
    kullanilan = set()
    for i, alt in enumerate(alternatifler):
        h = hucreler(alt["noktalar"])
        yid = eslestir(h, {k: v for k, v in bilinen.items() if k not in kullanilan})
        if yid in kullanilan:
            yid = hashlib.sha1(f"{yid}|{i}".encode()).hexdigest()[:10]
        kullanilan.add(yid)
        bilinen.setdefault(yid, sorted(h))
        k = rota_kaydi(rota["id"], ts, alt["ozet"], esikler)
        k.update({"hedef": rota["hedef"], "yon": rota["yon"], "alternatif": i, "yol_id": yid,
                  "etiket": etiket(alt["talimatlar"], alt["ozet"].get("lengthInMeters") or 0)})
        kayitlar.append(k)
    return kayitlar
