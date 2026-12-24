import csv
import html
import io
import json
import logging
import re
import threading
import time

import requests

from . import config as C
from . import hesap
from .http import LimitHatasi, istek

log = logging.getLogger("toplayici")

IZTEK = "https://openapi.izmir.bel.tr/api/iztek"
WEB_URL = "https://www.eshot.gov.tr/tr/OtobusumNerede/290"
CSV_KOK = "https://openfiles.izmir.bel.tr/211488/docs/"
CSVLER = {
    "duraklar": "eshot-otobus-duraklari.csv",
    "hatlar": "eshot-otobus-hatlari.csv",
    "guzergahlar": "eshot-otobus-hat-guzergahlari.csv",
}
CSV_SUTUN = {"duraklar": b"DURAK_ID;", "hatlar": b"HAT_NO;", "guzergahlar": b"HAT_NO;"}
IZTEK_ARALIK_SN = 1.3
LIMIT_TEKRAR = (2, 4)


class EshotHatasi(Exception):
    pass


_iztek_kilit = threading.Lock()
_son_istek = 0.0


def _rate_limit_mi(yanit) -> bool:
    if yanit.status_code == 429:
        return True
    try:
        mesaj = yanit.json().get("message")
    except (ValueError, AttributeError):
        return False
    return isinstance(mesaj, str) and bool(re.search(r"rate limit", mesaj, re.I))


def iztek_get(yol: str):
    """İZTEK saniyede ~1 istek kabul ediyor; istekler sıraya alınıp aralıklı atılır."""
    global _son_istek
    with _iztek_kilit:
        for deneme in range(len(LIMIT_TEKRAR) + 1):
            bekle = IZTEK_ARALIK_SN - (time.time() - _son_istek)
            if bekle > 0:
                time.sleep(bekle)
            try:
                yanit = istek("GET", f"{IZTEK}/{yol}")
                limit = _rate_limit_mi(yanit)
            except LimitHatasi:
                limit = True
            finally:
                _son_istek = time.time()
            if not limit:
                break
            if deneme == len(LIMIT_TEKRAR):
                raise LimitHatasi("İZTEK istek limiti aşıldı")
            time.sleep(LIMIT_TEKRAR[deneme])
    try:
        veri = yanit.json()
    except ValueError:
        raise EshotHatasi(f"İZTEK JSON dönmedi (HTTP {yanit.status_code})")
    if not yanit.ok:
        raise EshotHatasi(f"İZTEK HTTP {yanit.status_code}")
    return veri


class KonumSecici:
    """İZTEK aynı otobüsü donmuş eski konumlarıyla birlikte, sırasız döndürür; canlı olan en son değişendir."""

    def __init__(self):
        self.ilk_gorulme: dict = {}
        self.tur = 0

    def sec(self, hat: str, kayitlar: list[dict]) -> list[dict]:
        self.tur += 1
        adaylar: dict = {}
        for b in kayitlar:
            adaylar.setdefault(b["otobus_id"], {}).setdefault((b["enlem"], b["boylam"]), b)
        secilen = []
        for otobus_id, konumlar in adaylar.items():
            gecmis = self.ilk_gorulme.setdefault((hat, otobus_id), {})
            for k in konumlar:
                gecmis.setdefault(k, self.tur)
            en_yeni = max(gecmis.values())
            canli = [b for k, b in konumlar.items() if gecmis[k] == en_yeni]
            if len(canli) == 1:
                secilen.append(canli[0])
        return secilen


_secici = KonumSecici()


def hat_konumlari(hat: str) -> tuple[list, dict]:
    ham = iztek_get(f"hatotobuskonumlari/{hat}")
    if ham.get("HataVarMi"):
        raise EshotHatasi(ham.get("HataMesaj") or "İZTEK hat konumu hatası")
    kayitlar = []
    for b in ham.get("HatOtobusKonumlari") or []:
        enlem, boylam = hesap.koordinat(b.get("KoorX", 0)), hesap.koordinat(b.get("KoorY", 0))
        if not enlem or not boylam:
            continue
        kayitlar.append({"otobus_id": b.get("OtobusId"), "enlem": enlem, "boylam": boylam, "yon": b.get("Yon")})
    return _secici.sec(hat, kayitlar), ham


def durak_yaklasanlar(durak_id: int) -> tuple[list, list]:
    ham = iztek_get(f"duragayaklasanotobusler/{durak_id}")
    if isinstance(ham, dict) and ham.get("HataVarMi"):
        raise EshotHatasi(ham.get("HataMesaj") or "İZTEK durak hatası")
    liste = ham if isinstance(ham, list) else []
    otobusler = [{
        "otobus_id": b.get("OtobusId"),
        "hat": str(b.get("HatNumarasi")),
        "hat_adi": b.get("HatAdi"),
        "kalan_durak": b.get("KalanDurakSayisi"),
        "yon": b.get("HattinYonu"),
        "enlem": hesap.koordinat(b.get("KoorX", 0)),
        "boylam": hesap.koordinat(b.get("KoorY", 0)),
        "engelli": b.get("EngelliMi"),
        "bisiklet": b.get("BisikletAparatliMi"),
    } for b in liste]
    return otobusler, liste


class EshotWeb:
    """ESHOT 'Otobüsüm Nerede' sayfası: resmi kalan süre ve mesafe. Form anti-forgery token ister."""

    def __init__(self):
        self.oturum = requests.Session()
        self.token = None
        self.token_zamani = 0.0
        self._kilit = threading.Lock()

    def _token_al(self):
        yanit = istek("GET", WEB_URL, oturum=self.oturum)
        m = re.search(r'name="__RequestVerificationToken" type="hidden" value="([^"]+)"', yanit.text)
        if not m:
            raise EshotHatasi("ESHOT sayfasında doğrulama anahtarı bulunamadı")
        self.token, self.token_zamani = m.group(1), time.time()

    @staticmethod
    def _sure_sn(metin: str) -> int | None:
        if re.search(r"durakta", metin, re.I):
            return 0
        m = re.search(r"(\d+)\s*(saniye|sn|dk|dakika)", metin, re.I)
        if not m:
            return None
        n = int(m.group(1))
        return n if m.group(2).lower() in ("saniye", "sn") else n * 60

    @staticmethod
    def _mesafe_m(metin: str) -> int | None:
        if re.search(r"durakta", metin, re.I):
            return 0
        m = re.search(r"(\d+)", metin)
        return int(m.group(1)) if m else None

    def ayristir(self, sayfa: str) -> list:
        bas = sayfa.find("table-responsive only-desktop")
        if bas < 0:
            return []
        tablo = sayfa[bas:sayfa.find("</table>", bas)]
        sonuc = []
        for satir in re.findall(r"<tr[^>]*>([\s\S]*?)</tr>", tablo):
            hucreler = [html.unescape(re.sub(r"<[^>]+>", "", h)).strip() for h in re.findall(r"<td>([\s\S]*?)</td>", satir)]
            if len(hucreler) != 4 or not hucreler[0].isdigit():
                continue
            hat, hat_adi, mesafe, sure = hucreler
            sonuc.append({
                "hat": hat, "hat_adi": hat_adi,
                "mesafe_m": self._mesafe_m(mesafe), "kalan_sn": self._sure_sn(sure),
                "mesafe_metin": mesafe, "sure_metin": sure,
            })
        return sonuc

    def yaklasanlar(self, durak_id: int) -> list:
        with self._kilit:
            for deneme in range(2):
                if not self.token or time.time() - self.token_zamani > 1800 or deneme:
                    self._token_al()
                yanit = istek("POST", WEB_URL, oturum=self.oturum, allow_redirects=False, data={
                    "__RequestVerificationToken": self.token, "hatId": "", "durakId": str(durak_id), "hatYon": "1",
                })
                if yanit.status_code == 200 and "only-desktop" in yanit.text:
                    return self.ayristir(yanit.text)
            raise EshotHatasi(f"ESHOT sayfası yanıt vermedi (HTTP {yanit.status_code})")


def _csv_oku(yol) -> list[dict]:
    ham = yol.read_bytes()
    for kodlama in ("utf-8", "utf-8-sig", "cp1254"):
        try:
            metin = ham.decode(kodlama)
            break
        except UnicodeDecodeError:
            continue
    metin = metin.lstrip("﻿")
    return list(csv.DictReader(io.StringIO(metin), delimiter=";"))


def statik_indir(guncelleme_gun: int = 7, zorla: bool = False) -> None:
    C.STATIK.mkdir(parents=True, exist_ok=True)
    for ad, dosya in CSVLER.items():
        yol = C.STATIK / dosya
        yas_gun = (time.time() - yol.stat().st_mtime) / 86400 if yol.exists() else None
        if not zorla and yas_gun is not None and yas_gun < guncelleme_gun:
            continue
        try:
            yanit = istek("GET", CSV_KOK + dosya, timeout=60)
            yanit.raise_for_status()
            if CSV_SUTUN[ad] not in yanit.content[:200]:
                raise EshotHatasi(f"{dosya}: beklenen CSV gelmedi")
            gecici = yol.with_suffix(".tmp")
            gecici.write_bytes(yanit.content)
            gecici.replace(yol)
            log.info(f"Statik veri indirildi: {dosya} ({len(yanit.content) // 1024} KB)")
        except Exception as e:
            if yol.exists():
                log.warning(f"{dosya} güncellenemedi, eski kopya kullanılıyor: {e}")
            else:
                raise


_onbellek: dict = {}


def tablo(ad: str) -> list[dict]:
    yol = C.STATIK / CSVLER[ad]
    anahtar = (ad, yol.stat().st_mtime)
    if anahtar not in _onbellek:
        _onbellek[anahtar] = _csv_oku(yol)
    return _onbellek[anahtar]


def hatlari_dogrula(hatlar: list[str]) -> list[str]:
    mevcut = {r["HAT_NO"].strip() for r in tablo("hatlar")}
    return [h for h in hatlar if h not in mevcut]


def hat_bilgisi(hat: str) -> dict | None:
    for r in tablo("hatlar"):
        if r["HAT_NO"].strip() == hat:
            return r
    return None


def durak_hatlari(r: dict) -> set[str]:
    return {h.strip() for h in re.split(r"[-,\s]+", r.get("DURAKTAN_GECEN_HATLAR") or "") if h.strip()}


def durak_bilgileri() -> dict[int, dict]:
    return {int(r["DURAK_ID"]): {"durak_id": int(r["DURAK_ID"]), "ad": r["DURAK_ADI"].strip(),
                                 "enlem": hesap.koordinat(r["ENLEM"]), "boylam": hesap.koordinat(r["BOYLAM"])}
            for r in tablo("duraklar")}


def hatlar_statik_olustur(hatlar: list[str]) -> dict:
    guzergah: dict = {h: {"1": [], "2": []} for h in hatlar}
    for r in tablo("guzergahlar"):
        h = r["HAT_NO"].strip()
        if h in guzergah:
            yon = r["YON"].strip()
            guzergah[h].setdefault(yon, []).append([hesap.koordinat(r["ENLEM"]), hesap.koordinat(r["BOYLAM"])])
    hset = set(hatlar)
    duraklar = []
    for r in tablo("duraklar"):
        ortak = durak_hatlari(r) & hset
        if ortak:
            duraklar.append({
                "durak_id": int(r["DURAK_ID"]),
                "ad": r["DURAK_ADI"].strip(),
                "enlem": hesap.koordinat(r["ENLEM"]),
                "boylam": hesap.koordinat(r["BOYLAM"]),
                "hatlar": sorted(ortak),
            })
    sonuc = {"sema_surumu": C.SEMA_SURUMU, "hatlar": {}, "duraklar": duraklar}
    for h in hatlar:
        b = hat_bilgisi(h) or {}
        sonuc["hatlar"][h] = {
            "hat_no": h,
            "ad": (b.get("HAT_ADI") or "").strip(),
            "baslangic": (b.get("HAT_BASLANGIC") or "").strip(),
            "bitis": (b.get("HAT_BITIS") or "").strip(),
            "guzergah": {"gidis": guzergah[h].get("1", []), "donus": guzergah[h].get("2", [])},
            "durak_idleri": [d["durak_id"] for d in duraklar if h in d["hatlar"]],
        }
    return sonuc


def ornek_kaydet(ad: str, veri) -> None:
    yol = C.ORNEK_YANITLAR / ad
    if yol.exists():
        return
    yol.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(veri, str):
        yol.write_text(veri, encoding="utf-8")
    else:
        yol.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
