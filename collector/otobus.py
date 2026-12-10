# Otobüs süresi = TomTom otobüs modunda hattın kendi güzergahındaki yol süresi + durak sayısı × durak kaybı × durma olasılığı.
import logging
from datetime import datetime

from . import config as C
from . import eshot, hesap
from .http import istek

log = logging.getLogger("toplayici")

ROUTING = "https://api.tomtom.com/routing/1/calculateRoute/{a}:{b}/json"
DESTEK_NOKTA = 150
DURAK_ESLESME_M = 35
AYNI_DURAK_M = 80
BINIS_MAKS_M = 800
DURAK_KAYBI_SN = 26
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


def hazirla(cfg: dict) -> list[dict]:
    """Her hat ve yön için güzergah, üzerindeki duraklar ve eve en yakın biniş durağı."""
    statik = eshot.hatlar_statik_olustur(cfg["hatlar"])
    durak_bilgi = {d["durak_id"]: d for d in statik["duraklar"]}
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
            duraklar = []
            for durak_id in h["durak_idleri"]:
                d = durak_bilgi[durak_id]
                i, uzaklik = _en_yakin(noktalar, d["enlem"], d["boylam"])
                if uzaklik <= DURAK_ESLESME_M:
                    duraklar.append({"durak_id": durak_id, "ad": d["ad"], "enlem": d["enlem"], "boylam": d["boylam"], "konum_m": round(km[i])})
            duraklar.sort(key=lambda d: d["konum_m"])
            tekil = []
            for d in duraklar:
                if tekil and tekil[-1]["ad"] == d["ad"] and d["konum_m"] - tekil[-1]["konum_m"] < AYNI_DURAK_M:
                    continue
                tekil.append(d)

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


def sorgula(sayac, hy: dict) -> tuple[dict, list]:
    from .tomtom import _anahtar, KotaHatasi
    izin, neden = sayac.izin_var_mi()
    if not izin:
        raise KotaHatasi(neden)
    destek = _seyrelt(hy["noktalar"], DESTEK_NOKTA)
    a, b = destek[0], destek[-1]
    sayac.artir()
    yanit = istek(
        "POST",
        ROUTING.format(a=f"{a[0]},{a[1]}", b=f"{b[0]},{b[1]}"),
        params=[
            ("key", _anahtar()), ("traffic", "true"), ("travelMode", "bus"), ("departAt", "now"),
            ("computeTravelTimeFor", "all"),
            ("extendedRouteRepresentation", "travelTime"), ("extendedRouteRepresentation", "distance"),
        ],
        json={"supportingPoints": [{"latitude": e, "longitude": bo} for e, bo in destek]},
    )
    if yanit.status_code in (401, 403):
        from .tomtom import AnahtarYok
        raise AnahtarYok(f"TomTom anahtarı reddedildi (HTTP {yanit.status_code})")
    if not yanit.ok:
        raise RuntimeError(f"TomTom HTTP {yanit.status_code}: {yanit.text[:200]}")
    rota = yanit.json()["routes"][0]
    return rota["summary"], rota.get("progress") or []


def kayit(hy: dict, an: datetime, ozet: dict, progress: list, esikler: dict) -> dict:
    p = durma_olasiligi(an)
    durak_sayisi = len(hy["duraklar"])
    yol = {
        "su_an_sn": ozet.get("travelTimeInSeconds"),
        "trafiksiz_sn": ozet.get("noTrafficTravelTimeInSeconds"),
        "normal_sn": ozet.get("historicTrafficTravelTimeInSeconds"),
        "gecikme_sn": ozet.get("trafficDelayInSeconds"),
    }
    durak_kaybi = durak_sayisi * DURAK_KAYBI_SN * p
    otobus = {k: round(v + durak_kaybi) for k, v in yol.items() if k != "gecikme_sn" and v is not None}
    oran = hesap.oran(yol["su_an_sn"], yol["trafiksiz_sn"])

    ev_duragi = None
    if hy["binis"] and progress and yol["su_an_sn"]:
        toplam_m = ozet.get("lengthInMeters") or hy["uzunluk_m"]
        konum_m = hy["binis"]["konum_m"] * toplam_m / hy["uzunluk_m"]
        kadar_pay = min(1.0, _ilerleme_sn(progress, konum_m) / yol["su_an_sn"])
        kadar_durak = sum(1 for d in hy["duraklar"] if d["konum_m"] < hy["binis"]["konum_m"])
        sonra_durak = sum(1 for d in hy["duraklar"] if d["konum_m"] > hy["binis"]["konum_m"])
        normal = yol["normal_sn"] or yol["su_an_sn"]
        kayip = DURAK_KAYBI_SN * p
        ev_duragi = {
            "durak_id": hy["binis"]["durak_id"],
            "ad": hy["binis"]["ad"],
            "yuruyus_m": hy["binis"]["yuruyus_m"],
            "kadar_durak": kadar_durak,
            "kadar_su_an_sn": round(yol["su_an_sn"] * kadar_pay + kadar_durak * kayip),
            "kadar_normal_sn": round(normal * kadar_pay + kadar_durak * kayip),
            "sonra_durak": sonra_durak,
            "sonra_su_an_sn": round(yol["su_an_sn"] * (1 - kadar_pay) + sonra_durak * kayip),
            "sonra_normal_sn": round(normal * (1 - kadar_pay) + sonra_durak * kayip),
        }

    return {
        "ts": C.iso(an),
        "hat": hy["hat"],
        "yon": hy["yon"],
        "id": hy["id"],
        "ad": hy["ad"],
        "mesafe_m": ozet.get("lengthInMeters"),
        "durak_sayisi": durak_sayisi,
        "durma_olasiligi": p,
        "yol": yol,
        "otobus": otobus,
        "oran": oran,
        "seviye": hesap.seviye(oran, esikler),
        "ev_duragi": ev_duragi,
        "ham": ozet,
    }


def tur(cfg: dict, sayac, hazir: list[dict], an: datetime) -> list[dict]:
    from .http import hata_metni
    from .tomtom import AnahtarYok, KotaHatasi
    kayitlar = []
    for hy in hazir:
        try:
            ozet, progress = sorgula(sayac, hy)
            kayitlar.append(kayit(hy, an, ozet, progress, cfg["esikler"]))
        except (KotaHatasi, AnahtarYok) as e:
            log.warning(str(e))
            break
        except Exception as e:
            kayitlar.append({"ts": C.iso(an), "hat": hy["hat"], "yon": hy["yon"], "id": hy["id"], "hata": hata_metni(e)})
            log.warning(f"Hat {hy['id']} süresi alınamadı: {hata_metni(e)}")
    return kayitlar
