import logging
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from . import config as C
from . import otobus, tomtom, yerler, yol
from .http import LimitHatasi, hata_metni

log = logging.getLogger("toplayici")

SAATLER = range(6, 24)


def gece_saatleri(tarih: date, cfg: dict) -> list[int]:
    bolum = cfg.get("profil_bolum", 1)
    hafta = tarih.toordinal() // 7
    return [h for h in SAATLER if (h + hafta) % bolum == 0]


def gece_sorgu_sayisi(cfg: dict, hazir: list[dict], tarih: date) -> int:
    return len(gece_saatleri(tarih, cfg)) * (len(yerler.araba_rotalari(cfg)) + len(hazir))


def saatler(tarih: date, cfg: dict, simdi: datetime | None = None) -> list[str]:
    tz = ZoneInfo(cfg.get("saat_dilimi", "Europe/Istanbul"))
    simdi = simdi or C.simdi(cfg)
    sonuc = []
    for h in gece_saatleri(tarih, cfg):
        an = datetime.combine(tarih, time(h), tzinfo=tz)
        if an > simdi:
            sonuc.append(an.isoformat())
    return sonuc


def topla(cfg: dict, sayac, hazir: list[dict], tarih: date, kalibrasyonlar: dict, yollar: dict,
          simdi: datetime | None = None) -> tuple[dict, dict]:
    araba, hat = {}, {}
    gun = str(tarih.isoweekday())
    rotalar = yerler.araba_rotalari(cfg)
    for ts in saatler(tarih, cfg, simdi):
        an = datetime.fromisoformat(ts)
        hh = f"{an.hour:02d}"
        tomtom.tur_baslat()
        for rota in rotalar:
            try:
                alt = tomtom.rota_alternatifleri(sayac, rota["a"], rota["b"], depart_at=ts)
                araba[f"{rota['id']}_{gun}_{hh}"] = yol.araba_kayitlari(rota, ts, alt, cfg["esikler"], yollar)
            except tomtom.KotaHatasi as e:
                log.warning(f"Profil durdu: {e}")
                return araba, hat
            except (LimitHatasi, Exception) as e:
                log.warning(f"Profil {rota['id']} {hh}: {hata_metni(e)}")
        for hy in hazir:
            try:
                ozet, progress = otobus.sorgula(sayac, hy, depart_at=ts)
                hat[f"{hy['id']}_{gun}_{hh}"] = otobus.kayit(hy, an, ozet, progress, cfg["esikler"], kalibrasyonlar.get(hy["id"]))
            except tomtom.KotaHatasi as e:
                log.warning(f"Profil durdu: {e}")
                return araba, hat
            except (LimitHatasi, Exception) as e:
                log.warning(f"Profil {hy['id']} {hh}: {hata_metni(e)}")
    return araba, hat
