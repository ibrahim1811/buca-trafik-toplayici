from . import eshot, hesap


def en_yakin_duraklar(enlem: float, boylam: float, hatlar: list[str], adet: int = 3) -> list[dict]:
    hset = set(hatlar)
    adaylar = []
    for r in eshot.tablo("duraklar"):
        ortak = eshot.durak_hatlari(r) & hset
        if not ortak:
            continue
        d_enlem, d_boylam = hesap.koordinat(r["ENLEM"]), hesap.koordinat(r["BOYLAM"])
        adaylar.append({
            "durak_id": int(r["DURAK_ID"]),
            "ad": r["DURAK_ADI"].strip(),
            "enlem": d_enlem,
            "boylam": d_boylam,
            "hatlar": sorted(ortak),
            "mesafe_m": round(hesap.haversine_m(enlem, boylam, d_enlem, d_boylam)),
        })
    adaylar.sort(key=lambda d: d["mesafe_m"])
    return adaylar[:adet]
