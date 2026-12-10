import json
import logging
import threading
from urllib.parse import quote

from . import config as C
from . import hesap
from .http import LimitHatasi, istek
from .storage import json_yaz

log = logging.getLogger("toplayici")

ROUTING = "https://api.tomtom.com/routing/1/calculateRoute/{a}:{b}/json"
GEOCODE = "https://api.tomtom.com/search/2/geocode/{q}.json"

TAM_ADRES_TIPLERI = {"Point Address", "Address Range", "POI"}


class KotaHatasi(Exception):
    pass


class AnahtarYok(Exception):
    pass


class Sayac:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self._kilit = threading.Lock()
        self.veri = self._oku()

    def _oku(self) -> dict:
        if C.SAYAC_YOLU.exists():
            try:
                return json.loads(C.SAYAC_YOLU.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                pass
        return {"gun": "", "gunluk": 0, "ay": "", "aylik": 0, "durdurulan_gun": None}

    def _tazele(self) -> None:
        bugun = C.simdi(self.cfg).date().isoformat()
        if self.veri["gun"] != bugun:
            self.veri["gun"], self.veri["gunluk"] = bugun, 0
        if self.veri["ay"] != bugun[:7]:
            self.veri["ay"], self.veri["aylik"] = bugun[:7], 0

    def durum(self) -> dict:
        with self._kilit:
            self._tazele()
            return dict(self.veri)

    def izin_var_mi(self) -> tuple[bool, str | None]:
        with self._kilit:
            self._tazele()
            v, cfg = self.veri, self.cfg
            if v.get("durdurulan_gun") == v["gun"]:
                return False, "Bugün HTTP 429 alındı, TomTom yarına kadar durduruldu"
            gl, al = cfg.get("tomtom_gunluk_limit"), cfg.get("tomtom_aylik_limit")
            if gl and v["gunluk"] >= gl:
                return False, f"Günlük TomTom limiti doldu ({v['gunluk']}/{gl})"
            if al and v["aylik"] >= al:
                return False, f"Aylık TomTom limiti doldu ({v['aylik']}/{al})"
            return True, None

    def yaklasti_mi(self) -> str | None:
        v, cfg = self.durum(), self.cfg
        gl, al = cfg.get("tomtom_gunluk_limit"), cfg.get("tomtom_aylik_limit")
        if gl and v["gunluk"] >= gl * 0.9:
            return f"Günlük TomTom limitine yaklaşıldı: {v['gunluk']}/{gl}"
        if al and v["aylik"] >= al * 0.9:
            return f"Aylık TomTom limitine yaklaşıldı: {v['aylik']}/{al}"
        return None

    def artir(self) -> None:
        with self._kilit:
            self._tazele()
            self.veri["gunluk"] += 1
            self.veri["aylik"] += 1
            json_yaz(C.SAYAC_YOLU, self.veri)

    def bugun_durdur(self) -> None:
        with self._kilit:
            self._tazele()
            self.veri["durdurulan_gun"] = self.veri["gun"]
            json_yaz(C.SAYAC_YOLU, self.veri)


def _anahtar() -> str:
    k = C.tomtom_anahtari()
    if not k:
        raise AnahtarYok("TomTom API anahtarı yok (.env → TOMTOM_API_KEY)")
    return k


def _get(sayac: Sayac, url: str, params: dict):
    izin, neden = sayac.izin_var_mi()
    if not izin:
        raise KotaHatasi(neden)
    params = {**params, "key": _anahtar()}
    sayac.artir()
    try:
        yanit = istek("GET", url, params=params)
    except LimitHatasi:
        sayac.bugun_durdur()
        log.error("TomTom HTTP 429 döndü, bugün için TomTom sorguları durduruldu")
        raise
    if yanit.status_code in (401, 403):
        raise AnahtarYok(f"TomTom anahtarı reddedildi (HTTP {yanit.status_code})")
    yanit.raise_for_status()
    return yanit.json()


def geocode(sayac: Sayac, adres: str) -> dict | None:
    veri = _get(sayac, GEOCODE.format(q=quote(adres)), {"countrySet": "TR", "limit": 1, "language": "tr-TR"})
    sonuclar = veri.get("results") or []
    if not sonuclar:
        return None
    s = sonuclar[0]
    tip = s.get("type")
    return {
        "enlem": round(s["position"]["lat"], 6),
        "boylam": round(s["position"]["lon"], 6),
        "dogruluk": tip,
        "tam_mi": tip in TAM_ADRES_TIPLERI,
        "bulunan_adres": s.get("address", {}).get("freeformAddress"),
    }


def rota_sorgula(sayac: Sayac, a: dict, b: dict) -> tuple[dict, list]:
    url = ROUTING.format(a=f"{a['enlem']},{a['boylam']}", b=f"{b['enlem']},{b['boylam']}")
    veri = _get(sayac, url, {
        "traffic": "true",
        "travelMode": "car",
        "routeType": "fastest",
        "departAt": "now",
        "computeTravelTimeFor": "all",
    })
    rota = veri["routes"][0]
    noktalar = [[p["latitude"], p["longitude"]] for leg in rota.get("legs", []) for p in leg.get("points", [])]
    return rota["summary"], noktalar


def rota_kaydi(rota_id: str, ts: str, ozet: dict, esikler: dict) -> dict:
    su_an = ozet.get("travelTimeInSeconds")
    trafiksiz = ozet.get("noTrafficTravelTimeInSeconds")
    o = hesap.oran(su_an, trafiksiz)
    return {
        "ts": ts,
        "rota": rota_id,
        "su_an_sn": su_an,
        "trafiksiz_sn": trafiksiz,
        "normal_sn": ozet.get("historicTrafficTravelTimeInSeconds"),
        "olayli_sn": ozet.get("liveTrafficIncidentsTravelTimeInSeconds"),
        "gecikme_sn": ozet.get("trafficDelayInSeconds"),
        "mesafe_m": ozet.get("lengthInMeters"),
        "kalkis": ozet.get("departureTime"),
        "varis": ozet.get("arrivalTime"),
        "oran": o,
        "seviye": hesap.seviye(o, esikler),
        "ham": ozet,
    }
