import statistics
from collections import defaultdict
from datetime import datetime

from .kalibrasyon import Izdusum, _ts, gecis_zamani, kova, seferler, ESLESME_M

VARSAYILAN_BEKLEME_SN = 600
MAKS_FARK_SN = 90 * 60
MAKS_ORNEK = 30


def ornekler(hazir: list[dict], konum_kayitlari: list[dict]) -> dict[str, dict[str, list[float]]]:
    sonuc = {}
    for hy in hazir:
        izd = Izdusum(hy)
        izler = defaultdict(list)
        for k in konum_kayitlari:
            if k.get("hat") != hy["hat"] or "otobusler" not in k:
                continue
            t = _ts(k["ts"])
            for b in k["otobusler"]:
                s, mesafe = izd.konum(b["enlem"], b["boylam"])
                if mesafe <= ESLESME_M:
                    izler[b["otobus_id"]].append((t, s))
        orta = hy["uzunluk_m"] / 2
        gecisler = []
        for iz in izler.values():
            iz.sort()
            for sefer in seferler(iz):
                t = gecis_zamani(sefer, orta)
                if t is not None:
                    gecisler.append(t)
        gecisler.sort()
        kovalar = defaultdict(list)
        for t0, t1 in zip(gecisler, gecisler[1:]):
            if 0 < t1 - t0 <= MAKS_FARK_SN:
                kovalar[kova(datetime.fromtimestamp(t1, tz=_tz(konum_kayitlari)))].append(round(t1 - t0))
        if kovalar:
            sonuc[hy["id"]] = dict(kovalar)
    return sonuc


def _tz(konum_kayitlari):
    return datetime.fromisoformat(konum_kayitlari[0]["ts"]).tzinfo if konum_kayitlari else None


def guncelle(mevcut: dict | None, yeni: dict, maks: int = MAKS_ORNEK) -> dict:
    kovalar = {k: list(v) for k, v in ((mevcut or {}).get("kovalar") or {}).items()}
    for k, v in yeni.items():
        kovalar[k] = (kovalar.get(k, []) + list(v))[-maks:]
    return {"kovalar": kovalar}


def bekleme_sn(doc: dict | None, an: datetime) -> float:
    kovalar = (doc or {}).get("kovalar") or {}
    degerler = kovalar.get(kova(an)) or [x for v in kovalar.values() for x in v]
    return statistics.median(degerler) / 2 if degerler else VARSAYILAN_BEKLEME_SN
