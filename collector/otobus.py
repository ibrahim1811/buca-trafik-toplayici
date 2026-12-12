# Otobüs süresi = TomTom otobüs modunda hattın kendi güzergahındaki yol süresi + durak sayısı × durak kaybı × durma olasılığı.
import json
import logging
from datetime import datetime
from pathlib import Path

from . import config as C
from . import eshot, hesap
from .http import istek

log = logging.getLogger("toplayici")

ROUTING = "https://api.tomtom.com/routing/1/calculateRoute/{a}:{b}/json"
DESTEK_NOKTA = 150
DURAK_ESLESME_M = 35
AYNI_DURAK_M = 80
GTFS_ESLESME_M = 150
DURAK_SIRA_DOSYA = Path(__file__).with_name("durak_sira.json")
BINIS_MAKS_M = 800
DURAK_KAYBI_SN = 26
BOLUM_M = 2000
YONLER = {"gidis": "1", "donus": "2"}


def durma_olasiligi(an: datetime) -> float:
    s = an.hour + an.minute / 60
    if 7 <= s < 9.5 or 17 <= s < 19.5:
        p = 0.85
    elif 6 <= s < 21:
        p = 0.65
    else:
        p = 0.45
    if an.weekday() >= 5:
        p *= 0.85
    return round(p, 3)


def _seyrelt(noktalar: list, n: int) -> list:
    if len(noktalar) <= n:
        return noktalar
    adim = (len(noktalar) - 1) / (n - 1)
    return [noktalar[round(i * adim)] for i in range(n)]


def _kumulatif(noktalar: list) -> list[float]:
    km = [0.0]
    for i in range(1, len(noktalar)):
        km.append(km[-1] + hesap.haversine_m(*noktalar[i - 1], *noktalar[i]))
    return km


def _en_yakin(noktalar: list, enlem: float, boylam: float) -> tuple[int, float]:
    i = min(range(len(noktalar)), key=lambda k: hesap.haversine_m(enlem, boylam, *noktalar[k]))
    return i, hesap.haversine_m(enlem, boylam, *noktalar[i])


def bolum_sinirlari(uzunluk_m: float) -> list[int]:
    """Kalkış anını yakalamak için ilk sınır 50 m; sonra ~BOLUM_M aralıklarla, son sınır bitişe 50 m kala."""
    son = uzunluk_m - 50
    adet = max(1, round((son - 50) / BOLUM_M))
    adim = (son - 50) / adet
    return [round(50 + i * adim) for i in range(adet + 1)]


def _sirali_konum(noktalar: list, duraklar: list[dict]) -> list[tuple[int, float]]:
    """Durakları sırayı bozmadan güzergaha oturtur; aynı yoldan iki kez geçen hatlarda doğru geçişi seçer."""
    if not duraklar:
        return []
    uzaklik = [[hesap.haversine_m(d["enlem"], d["boylam"], e, b) for e, b in noktalar] for d in duraklar]
    maliyet = [u * u for u in uzaklik[0]]
    izler = []
    for satir in uzaklik[1:]:
        iz, en = [], 0
        for j in range(len(noktalar)):
            if maliyet[j] < maliyet[en]:
                en = j
            iz.append(en)
        maliyet = [maliyet[iz[j]] + satir[j] ** 2 for j in range(len(noktalar))]
        izler.append(iz)
    j = min(range(len(noktalar)), key=maliyet.__getitem__)
    yerler = [j]
    for iz in reversed(izler):
        j = iz[j]
        yerler.append(j)
    yerler.reverse()
    return [(j, uzaklik[n][j]) for n, j in enumerate(yerler)]


def _resmi_duraklar(idler: list[int], bilgi: dict[int, dict], noktalar: list, km: list[float]) -> list[dict]:
    adaylar = [bilgi[i] for i in idler if i in bilgi]
    adaylar = [d for d in adaylar if _en_yakin(noktalar, d["enlem"], d["boylam"])[1] <= GTFS_ESLESME_M]
    return [{"durak_id": d["durak_id"], "ad": d["ad"], "enlem": d["enlem"], "boylam": d["boylam"], "konum_m": round(km[i])}
            for d, (i, uzaklik) in zip(adaylar, _sirali_konum(noktalar, adaylar)) if uzaklik <= GTFS_ESLESME_M]


def _tahmini_duraklar(idler: list[int], bilgi: dict[int, dict], noktalar: list, km: list[float]) -> list[dict]:
    duraklar = []
    for durak_id in idler:
        d = bilgi[durak_id]
        i, uzaklik = _en_yakin(noktalar, d["enlem"], d["boylam"])
        if uzaklik <= DURAK_ESLESME_M:
            duraklar.append({"durak_id": durak_id, "ad": d["ad"], "enlem": d["enlem"], "boylam": d["boylam"], "konum_m": round(km[i])})
    duraklar.sort(key=lambda d: d["konum_m"])
    tekil = []
    for d in duraklar:
        if tekil and tekil[-1]["ad"] == d["ad"] and d["konum_m"] - tekil[-1]["konum_m"] < AYNI_DURAK_M:
            continue
        tekil.append(d)
    return tekil


def hazirla(cfg: dict) -> list[dict]:
    """Her hat ve yön için güzergah, üzerindeki duraklar ve eve en yakın biniş durağı."""
    statik = eshot.hatlar_statik_olustur(cfg["hatlar"])
    durak_bilgi = {d["durak_id"]: d for d in statik["duraklar"]}
    tum_duraklar = eshot.durak_bilgileri()
    sira = json.loads(DURAK_SIRA_DOSYA.read_text(encoding="utf-8"))
    ev = cfg["konumlar"].get("ev", {})
    ev_durak_idleri = {int(d["durak_id"]) for d in cfg.get("ev_duraklari", [])}
    sonuc = []
    for hat, h in statik["hatlar"].items():
        for yon in YONLER:
            noktalar = h["guzergah"][yon]
            if len(noktalar) < 2:
                log.warning(f"Hat {hat} {yon}: güzergah verisi yok")
                continue
            km = _kumulatif(noktalar)
            tekil = _resmi_duraklar(sira.get(hat, {}).get(yon, []), tum_duraklar, noktalar, km)
            if len(tekil) < 2:
                log.warning(f"Hat {hat} {yon}: resmi durak sırası yok, yakınlığa göre eşleniyor")
                tekil = _tahmini_duraklar(h["durak_idleri"], durak_bilgi, noktalar, km)

            binis = None
            tercih = [d for d in tekil if d["durak_id"] in ev_durak_idleri]
            if tercih and ev.get("enlem") is not None:
                b = min(tercih, key=lambda d: hesap.haversine_m(ev["enlem"], ev["boylam"], d["enlem"], d["boylam"]))
                binis = {**b, "yuruyus_m": round(hesap.haversine_m(ev["enlem"], ev["boylam"], b["enlem"], b["boylam"]))}
            elif ev.get("enlem") is not None and tekil:
                b = min(tekil, key=lambda d: hesap.haversine_m(ev["enlem"], ev["boylam"], d["enlem"], d["boylam"]))
                yuruyus = hesap.haversine_m(ev["enlem"], ev["boylam"], b["enlem"], b["boylam"])
                if yuruyus <= BINIS_MAKS_M:
                    binis = {**b, "yuruyus_m": round(yuruyus)}

            sonuc.append({
                "hat": hat,
                "yon": yon,
                "id": f"{hat}_{yon}",
                "ad": f"{h['baslangic']} → {h['bitis']}" if yon == "gidis" else f"{h['bitis']} → {h['baslangic']}",
                "noktalar": noktalar,
                "uzunluk_m": round(km[-1]),
                "bolum_sinirlari": bolum_sinirlari(km[-1]),
                "duraklar": tekil,
                "binis": binis,
            })
    return sonuc


def _ilerleme_sn(progress: list, konum_m: float) -> float:
    onceki = progress[0]
    for p in progress:
        if p["distanceInMeters"] >= konum_m:
            fark = p["distanceInMeters"] - onceki["distanceInMeters"]
            if fark <= 0:
                return p["travelTimeInSeconds"]
            oran = (konum_m - onceki["distanceInMeters"]) / fark
            return onceki["travelTimeInSeconds"] + oran * (p["travelTimeInSeconds"] - onceki["travelTimeInSeconds"])
        onceki = p
    return progress[-1]["travelTimeInSeconds"]


def sorgula(sayac, hy: dict, depart_at: str = "now") -> tuple[dict, list]:
    from .tomtom import _anahtar, cagir
    destek = _seyrelt(hy["noktalar"], DESTEK_NOKTA)
    a, b = destek[0], destek[-1]
    yanit = cagir(
        sayac,
        "POST",
        ROUTING.format(a=f"{a[0]},{a[1]}", b=f"{b[0]},{b[1]}"),
        params=[
            ("key", _anahtar()), ("traffic", "true"), ("travelMode", "bus"), ("departAt", depart_at),
            ("computeTravelTimeFor", "all"),
            ("extendedRouteRepresentation", "travelTime"), ("extendedRouteRepresentation", "distance"),
        ],
        json={"supportingPoints": [{"latitude": e, "longitude": bo} for e, bo in destek]},
    )
    if not yanit.ok:
        raise RuntimeError(f"TomTom HTTP {yanit.status_code}: {yanit.text[:200]}")
    rota = yanit.json()["routes"][0]
    return rota["summary"], rota.get("progress") or []


def _parcalar(hy: dict, an: datetime, progress: list, toplam_m: float, kal: dict | None) -> list[dict]:
    """Güzergahı kalibrasyon bölümlerine ayırır; her parçanın yol süresi, durakları ve çarpanı."""
    from .kalibrasyon import carpan
    olcek = toplam_m / hy["uzunluk_m"]
    sinirlar = hy["bolum_sinirlari"]
    kesimler = [0.0, *sinirlar, float(hy["uzunluk_m"])]
    parcalar = []
    for k in range(len(kesimler) - 1):
        bas, bit = kesimler[k], kesimler[k + 1]
        if bit <= bas:
            continue
        bolum = k - 1 if 0 < k < len(kesimler) - 2 else None
        f, n = carpan(kal, bolum, an) if bolum is not None else (1.0, 0)
        parcalar.append({
            "bas": bas, "bit": bit, "bolum": bolum, "f": f, "n": n,
            "yol_sn": _ilerleme_sn(progress, bit * olcek) - _ilerleme_sn(progress, bas * olcek),
        })
    return parcalar


def _sure(hy: dict, parcalar: list[dict], a: float, b: float, yol_olcek: float, kayip: float, kalibre: bool) -> float:
    toplam = 0.0
    for p in parcalar:
        x0, x1 = max(a, p["bas"]), min(b, p["bit"])
        if x1 <= x0:
            continue
        pay = (x1 - x0) / (p["bit"] - p["bas"])
        durak = sum(1 for d in hy["duraklar"] if x0 <= d["konum_m"] < x1)
        parca = p["yol_sn"] * yol_olcek * pay + durak * kayip
        toplam += parca * (p["f"] if kalibre else 1.0)
    return toplam


def kayit(hy: dict, an: datetime, ozet: dict, progress: list, esikler: dict, kal: dict | None = None) -> dict:
    p = durma_olasiligi(an)
    kayip = DURAK_KAYBI_SN * p
    yol = {
        "su_an_sn": ozet.get("travelTimeInSeconds"),
        "trafiksiz_sn": ozet.get("noTrafficTravelTimeInSeconds"),
        "normal_sn": ozet.get("historicTrafficTravelTimeInSeconds"),
        "gecikme_sn": ozet.get("trafficDelayInSeconds"),
    }
    su_an = yol["su_an_sn"] or 1
    toplam_m = ozet.get("lengthInMeters") or hy["uzunluk_m"]
    if not progress:
        progress = [{"distanceInMeters": 0, "travelTimeInSeconds": 0}, {"distanceInMeters": toplam_m, "travelTimeInSeconds": su_an}]
    parcalar = _parcalar(hy, an, progress, toplam_m, kal)
    L = float(hy["uzunluk_m"])
    olcekler = {k: (yol[k] or su_an) / su_an for k in ("su_an_sn", "trafiksiz_sn", "normal_sn")}

    otobus = {k: round(_sure(hy, parcalar, 0, L, o, kayip, True)) for k, o in olcekler.items()}
    otobus_ham = {k: round(_sure(hy, parcalar, 0, L, o, kayip, False)) for k, o in olcekler.items()}
    oran = hesap.oran(yol["su_an_sn"], yol["trafiksiz_sn"])

    ev_duragi = None
    if hy["binis"]:
        x = float(hy["binis"]["konum_m"])
        ev_duragi = {
            "durak_id": hy["binis"]["durak_id"],
            "ad": hy["binis"]["ad"],
            "yuruyus_m": hy["binis"]["yuruyus_m"],
            "kadar_durak": sum(1 for d in hy["duraklar"] if d["konum_m"] < x),
            "kadar_su_an_sn": round(_sure(hy, parcalar, 0, x, 1.0, kayip, True)),
            "kadar_normal_sn": round(_sure(hy, parcalar, 0, x, olcekler["normal_sn"], kayip, True)),
            "sonra_durak": sum(1 for d in hy["duraklar"] if d["konum_m"] > x),
            "sonra_su_an_sn": round(_sure(hy, parcalar, x, L, 1.0, kayip, True)),
            "sonra_normal_sn": round(_sure(hy, parcalar, x, L, olcekler["normal_sn"], kayip, True)),
        }

    bolumler = [
        {"bolum": q["bolum"], "bas_m": round(q["bas"]), "bit_m": round(q["bit"]), "yol_sn": round(q["yol_sn"], 1),
         "durak": sum(1 for d in hy["duraklar"] if q["bas"] <= d["konum_m"] < q["bit"]), "f": q["f"], "n": q["n"]}
        for q in parcalar if q["bolum"] is not None
    ]
    kalibre = [q for q in bolumler if q["n"]]
    return {
        "ts": C.iso(an),
        "hat": hy["hat"],
        "yon": hy["yon"],
        "id": hy["id"],
        "ad": hy["ad"],
        "mesafe_m": ozet.get("lengthInMeters"),
        "durak_sayisi": len(hy["duraklar"]),
        "durma_olasiligi": p,
        "yol": yol,
        "otobus": otobus,
        "otobus_ham": otobus_ham,
        "kalibrasyon": {
            "bolum": len(bolumler),
            "kalibre_bolum": len(kalibre),
            "carpan": round(otobus["su_an_sn"] / otobus_ham["su_an_sn"], 3) if otobus_ham["su_an_sn"] else 1.0,
        },
        "bolumler": bolumler,
        "oran": oran,
        "seviye": hesap.seviye(oran, esikler),
        "ev_duragi": ev_duragi,
        "duraklar": [
            {
                "id": d["durak_id"], "ad": d["ad"], "m": d["konum_m"], "enlem": d.get("enlem"), "boylam": d.get("boylam"),
                "su_an": round(_sure(hy, parcalar, 0, d["konum_m"], 1.0, kayip, True)),
                "normal": round(_sure(hy, parcalar, 0, d["konum_m"], olcekler["normal_sn"], kayip, True)),
                "trafiksiz": round(_sure(hy, parcalar, 0, d["konum_m"], olcekler["trafiksiz_sn"], kayip, True)),
            }
            for d in hy["duraklar"]
        ],
        "ham": ozet,
    }


_KATLA = str.maketrans("İIıŞşĞğÜüÖöÇç", "iiissgguuoocc")


def _katla(metin: str) -> str:
    return " ".join(str(metin).translate(_KATLA).lower().split())


def _eslesir(durak: dict, aranan, tam: bool = False) -> bool:
    if isinstance(aranan, int) or str(aranan).isdigit():
        return int(aranan) == int(durak["id"])
    return _katla(aranan) == _katla(durak["ad"]) if tam else _katla(aranan) in _katla(durak["ad"])


def eslestirici(kayitlar: list[dict], aranan):
    tam = any(_eslesir(d, aranan, True) for k in kayitlar for d in k.get("duraklar") or [])
    return lambda d: _eslesir(d, aranan, tam)


def durak_arasi(kayit: dict, binis, inis) -> dict | None:
    duraklar = kayit.get("duraklar") or []
    bin_mi, in_mi = eslestirici([kayit], binis), eslestirici([kayit], inis)
    en_iyi = None
    for i, b in enumerate(duraklar):
        if not bin_mi(b):
            continue
        for j in range(i + 1, len(duraklar)):
            if in_mi(duraklar[j]):
                if en_iyi is None or j - i < en_iyi[1] - en_iyi[0]:
                    en_iyi = (i, j)
                break
    if en_iyi is None:
        return None
    b, n = duraklar[en_iyi[0]], duraklar[en_iyi[1]]
    return {
        "hat": kayit["hat"], "yon": kayit["yon"], "ad": kayit.get("ad"), "ts": kayit.get("ts"),
        "binis": b, "inis": n, "durak": en_iyi[1] - en_iyi[0], "mesafe_m": n["m"] - b["m"],
        **{f"{k}_sn": n[k] - b[k] for k in ("su_an", "normal", "trafiksiz")},
    }


def tur(cfg: dict, sayac, hazir: list[dict], an: datetime, kalibrasyonlar: dict | None = None) -> list[dict]:
    from .http import LimitHatasi, hata_metni
    from .tomtom import AnahtarYok, KotaHatasi, tur_baslat
    tur_baslat()
    kayitlar = []
    for i, hy in enumerate(hazir):
        try:
            ozet, progress = sorgula(sayac, hy)
            kayitlar.append(kayit(hy, an, ozet, progress, cfg["esikler"], (kalibrasyonlar or {}).get(hy["id"])))
        except LimitHatasi:
            kayitlar += [{"ts": C.iso(an), "hat": h["hat"], "yon": h["yon"], "id": h["id"], "hata": "limit"} for h in hazir[i:]]
            sayac.tur_birakildi()
            log.warning(f"TomTom 429: otobüs turu {hy['id']} noktasında bırakıldı")
            break
        except (KotaHatasi, AnahtarYok) as e:
            log.warning(str(e))
            break
        except Exception as e:
            kayitlar.append({"ts": C.iso(an), "hat": hy["hat"], "yon": hy["yon"], "id": hy["id"], "hata": hata_metni(e)})
            log.warning(f"Hat {hy['id']} süresi alınamadı: {hata_metni(e)}")
    return kayitlar
