from datetime import datetime

MAKS_DEGER = 8
DILIM_DK = 30


def anahtar(ts: str) -> tuple[str, str]:
    an = datetime.fromisoformat(ts)
    dk = (an.minute // DILIM_DK) * DILIM_DK
    return str(an.isoweekday()), f"{an.hour:02d}:{dk:02d}"


def _ekle(degerler: dict, gun: str, dilim: str, deger) -> None:
    liste = degerler.setdefault(gun, {}).setdefault(dilim, [])
    liste.append(deger)
    del liste[:-MAKS_DEGER]


def araba_ekle(doc: dict | None, kayit: dict) -> dict | None:
    if "su_an_sn" not in kayit or kayit.get("su_an_sn") is None:
        return doc
    doc = doc or {"degerler": {}}
    doc.update({k: kayit[k] for k in ("rota", "yol_id", "etiket", "mesafe_m") if k in kayit})
    gun, dilim = anahtar(kayit["ts"])
    _ekle(doc["degerler"], gun, dilim, kayit["su_an_sn"])
    return doc


def hat_ekle(doc: dict | None, kayit: dict) -> dict | None:
    duraklar = kayit.get("duraklar") or []
    if len(duraklar) < 2 or not duraklar[-1]["su_an"]:
        return doc
    doc = doc or {"degerler": {}, "sekil": {}}
    doc.update({"hat": kayit["hat"], "yon": kayit["yon"], "ad": kayit.get("ad"),
                "duraklar": [{k: d.get(k) for k in ("id", "ad", "enlem", "boylam", "m")} for d in duraklar]})
    toplam = duraklar[-1]["su_an"]
    gun, dilim = anahtar(kayit["ts"])
    _ekle(doc["degerler"], gun, dilim, toplam)
    doc["sekil"].setdefault(gun, {})[dilim] = [round(d["su_an"] / toplam, 4) for d in duraklar]
    return doc
