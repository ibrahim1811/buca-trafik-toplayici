import statistics

from . import hesap

MIN_OLCUM = 3
MAKS_ARABA = 3
MAKS_OTOBUS = 5
EN_IYI = 3
YURUME_HIZI = 1.2
YURUME_KATSAYI = 1.3
YAKIN_DURAK_M = 500
YER_YAKIN_M = 300
AKTARMA_YURUME_M = 250
SEMA_SURUMU = 1
DILIMLER = [f"{h:02d}:{m:02d}" for h in range(6, 24) for m in (0, 30)]


def _p80(v: list) -> float:
    s = sorted(v)
    return s[min(len(s) - 1, round(0.8 * (len(s) - 1)))]


def _medyan_oran(ciftler: list[tuple[float, float]]) -> float:
    oranlar = [a / b for a, b in ciftler if a and b]
    return statistics.median(oranlar) if oranlar else 1.0


def _profil_alt(profiller: dict, rota: str, gun: str, dilim: str) -> list[dict]:
    return (profiller.get(f"araba_{rota}_{gun}_{dilim[:2]}") or {}).get("alternatifler") or []


def araba_secenekleri(kova_doclari: list[dict], profiller: dict, rota: str, gun: str, dilim: str) -> list[dict]:
    yollar = {d["yol_id"]: d for d in kova_doclari if d.get("rota") == rota}
    profil_simdi = {a["yol_id"]: a for a in _profil_alt(profiller, rota, gun, dilim) if a.get("su_an_sn")}
    sonuc = []
    for yid in set(yollar) | set(profil_simdi):
        d = yollar.get(yid, {})
        degerler = ((d.get("degerler") or {}).get(gun) or {}).get(dilim) or []
        etiket = d.get("etiket") or profil_simdi.get(yid, {}).get("etiket")
        mesafe = d.get("mesafe_m") or profil_simdi.get(yid, {}).get("mesafe_m")
        if len(degerler) >= MIN_OLCUM:
            sonuc.append({"yol_id": yid, "etiket": etiket, "sure_sn": round(statistics.median(degerler)),
                          "p80_sn": round(_p80(degerler)), "mesafe_m": mesafe, "kaynak": "olcum", "n": len(degerler)})
        elif yid in profil_simdi:
            ciftler = []
            for g, dilimler in (d.get("degerler") or {}).items():
                for dl, v in dilimler.items():
                    p = next((a for a in _profil_alt(profiller, rota, g, dl) if a["yol_id"] == yid), None)
                    if p and v:
                        ciftler.append((statistics.median(v), p["su_an_sn"]))
            sure = round(profil_simdi[yid]["su_an_sn"] * _medyan_oran(ciftler))
            sonuc.append({"yol_id": yid, "etiket": etiket, "sure_sn": sure, "p80_sn": None, "mesafe_m": mesafe,
                          "kaynak": "profil", "n": len(degerler)})
    return sorted(sonuc, key=lambda s: s["sure_sn"])[:MAKS_ARABA]


def _toplam(kayit: dict) -> float | None:
    d = kayit.get("duraklar") or []
    return d[-1]["su_an"] if d else None


def hat_orani(kova_doc: dict | None, profiller: dict, hy_id: str) -> float:
    ciftler = []
    for g, dilimler in ((kova_doc or {}).get("degerler") or {}).items():
        for dl, v in dilimler.items():
            p = profiller.get(f"hat_{hy_id}_{g}_{dl[:2]}")
            if p and v:
                ciftler.append((statistics.median(v), _toplam(p)))
    return _medyan_oran(ciftler)


def hat_kaydi(kova_doc: dict | None, profil_kayit: dict | None, gun: str, dilim: str, oran: float = 1.0) -> dict | None:
    v = (((kova_doc or {}).get("degerler") or {}).get(gun) or {}).get(dilim) or []
    if len(v) >= MIN_OLCUM:
        sekil = kova_doc["sekil"].get(gun, {}).get(dilim)
        if not sekil or len(sekil) != len(kova_doc["duraklar"]):
            return None
        toplam = statistics.median(v)
        duraklar = [{**d, "su_an": round(f * toplam)} for d, f in zip(kova_doc["duraklar"], sekil)]
        return {"hat": kova_doc["hat"], "yon": kova_doc["yon"], "ad": kova_doc.get("ad"), "duraklar": duraklar,
                "kaynak": "olcum", "n": len(v)}
    if profil_kayit and profil_kayit.get("duraklar"):
        duraklar = [{k: d.get(k) for k in ("id", "ad", "enlem", "boylam")} | {"su_an": round(d["su_an"] * oran)}
                    for d in profil_kayit["duraklar"]]
        return {"hat": profil_kayit["hat"], "yon": profil_kayit["yon"], "ad": profil_kayit.get("ad"),
                "duraklar": duraklar, "kaynak": "profil", "n": len(v)}
    return None


def _yurume(a: dict, b: dict) -> float:
    return hesap.haversine_m(a["enlem"], a["boylam"], b["enlem"], b["boylam"]) * YURUME_KATSAYI


def _adaylar(kayit: dict, nokta: dict, idler: list[int] | None) -> list[tuple[int, float]]:
    sonuc = []
    for i, d in enumerate(kayit.get("duraklar") or []):
        if d.get("enlem") is None:
            continue
        if idler is not None:
            if int(d["id"]) in idler or _yurume(nokta, d) <= YER_YAKIN_M * YURUME_KATSAYI:
                sonuc.append((i, _yurume(nokta, d)))
        elif _yurume(nokta, d) <= YAKIN_DURAK_M * YURUME_KATSAYI:
            sonuc.append((i, _yurume(nokta, d)))
    return sonuc


def otobus_yapisi(sablonlar: list[dict], baslangic: dict, binis_idler: list[int] | None,
                  bitis: dict, inis_idler: list[int] | None) -> list[dict]:
    yapi = []
    anahtar = lambda k: f"{k['hat']}_{k['yon']}"
    for x in sablonlar:
        xd = x["duraklar"]
        for i, y1 in _adaylar(x, baslangic, binis_idler):
            for j, y2 in _adaylar(x, bitis, inis_idler):
                if j > i:
                    yapi.append({"bacaklar": [(anahtar(x), xd[i]["id"], xd[j]["id"])], "yurumeler": [y1, y2]})
            for y in sablonlar:
                if y["hat"] == x["hat"]:
                    continue
                yd = y["duraklar"]
                hedefler = _adaylar(y, bitis, inis_idler)
                if not hedefler:
                    continue
                for t1 in range(i + 1, len(xd)):
                    if xd[t1].get("enlem") is None:
                        continue
                    for t2, d2 in enumerate(yd):
                        if d2.get("enlem") is None:
                            continue
                        aktarma_m = hesap.haversine_m(xd[t1]["enlem"], xd[t1]["boylam"], d2["enlem"], d2["boylam"])
                        if aktarma_m > AKTARMA_YURUME_M:
                            continue
                        for son, y3 in hedefler:
                            if son > t2:
                                yapi.append({"bacaklar": [(anahtar(x), xd[i]["id"], xd[t1]["id"]),
                                                          (anahtar(y), d2["id"], yd[son]["id"])],
                                             "yurumeler": [y1, aktarma_m * YURUME_KATSAYI, y3]})
    return yapi


def otobus_secenekleri(yapi: list[dict], kayitlar: dict[str, dict], bekleme) -> list[dict]:
    zaman = {k: {d["id"]: d for d in v["duraklar"]} for k, v in kayitlar.items()}
    en_iyi = {}
    for y in yapi:
        bacaklar, bekleme_top, sure_top, kaynak, n = [], 0.0, 0.0, "olcum", None
        gecerli = True
        for hy, b, i in y["bacaklar"]:
            z = zaman.get(hy)
            if not z or b not in z or i not in z or z[i]["su_an"] < z[b]["su_an"]:
                gecerli = False
                break
            k = kayitlar[hy]
            sure = z[i]["su_an"] - z[b]["su_an"]
            bek = bekleme(hy)
            bekleme_top += bek
            sure_top += sure
            if k.get("kaynak") == "profil":
                kaynak = "profil"
            n = k.get("n", 0) if n is None else min(n, k.get("n", 0))
            bacaklar.append({"hat": k["hat"], "yon": k["yon"], "binis": {"id": b, "ad": z[b]["ad"]},
                             "inis": {"id": i, "ad": z[i]["ad"]}, "sure_sn": round(sure)})
        if not gecerli:
            continue
        yurume = sum(y["yurumeler"])
        toplam = round(yurume / YURUME_HIZI + bekleme_top + sure_top)
        anahtar = tuple(b["hat"] for b in bacaklar)
        if anahtar not in en_iyi or toplam < en_iyi[anahtar]["sure_sn"]:
            en_iyi[anahtar] = {"bacaklar": bacaklar, "bekleme_sn": round(bekleme_top), "yurume_m": round(yurume),
                               "sure_sn": toplam, "kaynak": kaynak, "n": n or 0}
    return sorted(en_iyi.values(), key=lambda s: s["sure_sn"])[:MAKS_OTOBUS]


def _ozet(s: dict) -> str:
    return " → ".join(b["hat"] for b in s["bacaklar"])


def belge(hedef: str, yon: str, gun: str, kovalar: dict, guncelleme: str | None = None) -> dict:
    en_iyi = {}
    for mod in ("araba", "otobus"):
        adaylar = [(dl, k[mod][0]) for dl, k in kovalar.items() if k.get(mod)]
        adaylar.sort(key=lambda x: x[1]["sure_sn"])
        en_iyi[mod] = [{"saat": dl, "sure_sn": s["sure_sn"],
                        **({"yol_id": s["yol_id"], "etiket": s["etiket"]} if mod == "araba" else {"ozet": _ozet(s)})}
                       for dl, s in adaylar[:EN_IYI]]
    return {"hedef": hedef, "yon": yon, "gun": gun, "guncelleme": guncelleme, "sema_surumu": SEMA_SURUMU,
            "kovalar": kovalar, "en_iyi": en_iyi}
