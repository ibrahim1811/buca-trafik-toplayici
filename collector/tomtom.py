import json
import logging
import threading
import time
from urllib.parse import quote

from . import config as C
from . import hesap
from .http import LimitHatasi, istek
from .storage import json_yaz

log = logging.getLogger("toplayici")

ROUTING = "https://api.tomtom.com/routing/1/calculateRoute/{a}:{b}/json"
GEOCODE = "https://api.tomtom.com/search/2/geocode/{q}.json"

TUR_BIRAKMA_SINIRI = 3
AYNI_OLAY_SN = 120
ISTEK_ARASI_SN = 0.5
LIMIT_BEKLEMELER = (2, 5)
RETRY_AFTER_UST = 30
TUR_BUTCE_SN = 60

_kapi_kilit = threading.Lock()
_son_istek = 0.0
_kalan_bekleme = TUR_BUTCE_SN

TAM_ADRES_TIPLERI = {"Point Address", "Address Range", "POI"}


class KotaHatasi(Exception):
    pass


class AnahtarYok(Exception):
    pass


class Sayac:
    def __init__(self, cfg: dict, depo=None):
        self.cfg = cfg
        self.depo = depo
        self._kilit = threading.Lock()
        self._son_birakma = None
        self.veri = self._oku()
        self._depodan_yukle()

    def _oku(self) -> dict:
        veri = {"gun": "", "gunluk": 0, "ay": "", "aylik": 0, "durdurulan_gun": None, "birakilan": 0}
        if C.SAYAC_YOLU.exists():
            try:
                veri.update(json.loads(C.SAYAC_YOLU.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                pass
        return veri

    def _depo_cagir(self, ad: str, *arg):
        if self.depo is None:
            return None
        try:
            return getattr(self.depo, ad)(*arg)
        except Exception as e:
            log.warning(f"Sayaç deposu ({ad}) kullanılamadı, yerel sayaç: {e}")
            self.depo = None
            return None

    def _depodan_yukle(self) -> None:
        with self._kilit:
            self._tazele()
            d = self._depo_cagir("oku", self.veri["gun"], self.veri["ay"])
            if d:
                self.veri["gunluk"] = int(d.get("gunluk", 0))
                self.veri["aylik"] = int(d.get("aylik", 0))
                self.veri["birakilan"] = int(d.get("birakilan", 0))
                self.veri["durdurulan_gun"] = self.veri["gun"] if d.get("durdurulan") else None

    def _tazele(self) -> None:
        bugun = C.simdi(self.cfg).date().isoformat()
        if self.veri["gun"] != bugun:
            self.veri["gun"], self.veri["gunluk"], self.veri["birakilan"] = bugun, 0, 0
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
                return False, "TomTom bugün için durduruldu (tekrarlanan 429)"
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
            self._depo_cagir("artir", self.veri["gun"], self.veri["ay"])

    def tur_birakildi(self) -> None:
        with self._kilit:
            self._tazele()
            an = time.monotonic()
            if self._son_birakma is not None and an - self._son_birakma < AYNI_OLAY_SN:
                return
            self._son_birakma = an
            self.veri["birakilan"] += 1
            alanlar = {"birakilan": self.veri["birakilan"]}
            if self.veri["birakilan"] >= TUR_BIRAKMA_SINIRI:
                self.veri["durdurulan_gun"] = self.veri["gun"]
                alanlar["durdurulan"] = True
                log.error(f"TomTom {TUR_BIRAKMA_SINIRI}. kez 429 ile tur bıraktı, bugün için durduruldu")
            json_yaz(C.SAYAC_YOLU, self.veri)
            self._depo_cagir("yaz", self.veri["gun"], alanlar)


def _anahtar() -> str:
    k = C.tomtom_anahtari()
    if not k:
        raise AnahtarYok("TomTom API anahtarı yok (.env → TOMTOM_API_KEY)")
    return k


def tur_baslat(butce_sn: float = TUR_BUTCE_SN) -> None:
    global _kalan_bekleme
    _kalan_bekleme = butce_sn


def _aralik_bekle() -> None:
    global _son_istek
    fark = ISTEK_ARASI_SN - (time.monotonic() - _son_istek)
    if fark > 0:
        time.sleep(fark)
    _son_istek = time.monotonic()


def cagir(sayac: Sayac, method: str, url: str, **kw):
    global _kalan_bekleme
    with _kapi_kilit:
        for deneme in range(len(LIMIT_BEKLEMELER) + 1):
            izin, neden = sayac.izin_var_mi()
            if not izin:
                raise KotaHatasi(neden)
            _aralik_bekle()
            sayac.artir()
            try:
                yanit = istek(method, url, **kw)
            except LimitHatasi as e:
                if deneme == len(LIMIT_BEKLEMELER):
                    raise
                bekle = min(e.retry_after, RETRY_AFTER_UST) if e.retry_after else LIMIT_BEKLEMELER[deneme]
                if bekle > _kalan_bekleme:
                    raise LimitHatasi("429, tur bekleme bütçesi doldu") from e
                _kalan_bekleme -= bekle
                log.warning(f"TomTom 429, {bekle:g} sn sonra tekrar")
                time.sleep(bekle)
                continue
            if yanit.status_code in (401, 403):
                raise AnahtarYok(f"TomTom anahtarı reddedildi (HTTP {yanit.status_code})")
            return yanit


def _get(sayac: Sayac, url: str, params: dict):
    yanit = cagir(sayac, "GET", url, params={**params, "key": _anahtar()})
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


def rota_alternatifleri(sayac: Sayac, a: dict, b: dict, depart_at: str = "now") -> list[dict]:
    url = ROUTING.format(a=f"{a['enlem']},{a['boylam']}", b=f"{b['enlem']},{b['boylam']}")
    veri = _get(sayac, url, {
        "traffic": "true",
        "travelMode": "car",
        "routeType": "fastest",
        "departAt": depart_at,
        "computeTravelTimeFor": "all",
        "maxAlternatives": 2,
        "instructionsType": "text",
        "language": "tr-TR",
    })
    return [{
        "ozet": r["summary"],
        "noktalar": [[p["latitude"], p["longitude"]] for leg in r.get("legs", []) for p in leg.get("points", [])],
        "talimatlar": (r.get("guidance") or {}).get("instructions") or [],
    } for r in veri.get("routes", [])]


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
