import argparse
import logging
import sys
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from bulut import ayarlar
from collector import config as C
from collector import aralik, eshot, kova, oneri, otobus, profil, tomtom, yerler
from collector.firestore import FirestoreSayacDeposu, Yukleyici
from collector.http import hata_metni

log = logging.getLogger("toplayici")
PAZARTESI = date(2026, 12, 14)
ARABA_ALANLAR = ("ts", "yol_id", "etiket", "su_an_sn", "mesafe_m")


def kovalari_guncelle(y, tarih: str) -> dict:
    kovalar = y.kovalari_oku()
    gruplar = defaultdict(list)
    for k in y.gun_tomtom_oku(tarih):
        if k.get("yol_id"):
            gruplar[f"araba_{k['rota']}_{k['yol_id']}"].append(k)
    for k in y.gun_oku(tarih)[1]:
        if k.get("duraklar"):
            gruplar[f"hat_{k['id']}"].append(k)
    for anahtar, kayitlar in gruplar.items():
        doc = kovalar.get(anahtar)
        for k in sorted(kayitlar, key=lambda x: x["ts"]):
            doc = (kova.araba_ekle if anahtar.startswith("araba_") else kova.hat_ekle)(doc, k)
        if doc:
            kovalar[anahtar] = doc
            y.kova_yaz(anahtar, doc)
    log.info(f"{tarih}: {len(gruplar)} kova güncellendi")
    return kovalar


def araliklari_guncelle(y, tarih: str, hazir: list[dict]) -> dict:
    mevcut = y.araliklari_oku()
    konum = y.gun_oku(tarih)[0]
    for hy_id, yeni in aralik.ornekler(hazir, konum).items():
        mevcut[hy_id] = aralik.guncelle(mevcut.get(hy_id), yeni)
        y.aralik_yaz(hy_id, mevcut[hy_id])
    return mevcut


def profili_topla(y, cfg, hazir, bugun: date):
    sayac = tomtom.Sayac(cfg, FirestoreSayacDeposu(y.db))
    yollar = y.yollar_oku()
    araba, hat = profil.topla(cfg, sayac, hazir, bugun, y.kalibrasyonlari_oku(), yollar)
    for k, v in araba.items():
        y.profil_yaz(f"araba_{k}", {"alternatifler": [{a: x.get(a) for a in ARABA_ALANLAR} for x in v]})
    for k, v in hat.items():
        y.profil_yaz(f"hat_{k}", {"hat": v.get("hat"), "yon": v.get("yon"), "ad": v.get("ad"), "ts": v.get("ts"),
                                  "duraklar": [{a: d.get(a) for a in ("id", "ad", "su_an")} for d in v.get("duraklar") or []]})
    y.yollar_yaz(yollar)
    log.info(f"Profil: {len(araba)} araba, {len(hat)} hat sorgusu")


def _sablonlar(hazir: list[dict]) -> list[dict]:
    return [{"hat": h["hat"], "yon": h["yon"],
             "duraklar": [{"id": d["durak_id"], "ad": d["ad"], "enlem": d["enlem"], "boylam": d["boylam"]} for d in h["duraklar"]]}
            for h in hazir]


def _an(cfg: dict, gun: str, dilim: str) -> datetime:
    h, m = map(int, dilim.split(":"))
    return datetime.combine(PAZARTESI + timedelta(days=int(gun) - 1), time(h, m), tzinfo=ZoneInfo(cfg["saat_dilimi"]))


def onerileri_uret(y, cfg, hazir, kovalar: dict, araliklar: dict, guncelleme: str) -> int:
    profiller = y.profil_oku_hepsi()
    ev = cfg["konumlar"]["ev"]
    sablonlar = _sablonlar(hazir)
    araba_doclari = [d for k, d in kovalar.items() if k.startswith("araba_")]
    hy_idler = [h["id"] for h in hazir]
    oranlar = {hy: oneri.hat_orani(kovalar.get(f"hat_{hy}"), profiller, hy) for hy in hy_idler}
    adet = 0
    for yer in cfg["yerler"]:
        for yon in yerler.YONLER:
            if yon == "git":
                yapi = oneri.otobus_yapisi(sablonlar, ev, None, yer, yer["duraklar_git"])
            else:
                yapi = oneri.otobus_yapisi(sablonlar, yer, yer["duraklar_don"], ev, None)
            rota = f"{yer['id']}_{yon}"
            for gun in map(str, range(1, 8)):
                kovalar_belge = {}
                for dilim in oneri.DILIMLER:
                    araba = oneri.araba_secenekleri(araba_doclari, profiller, rota, gun, dilim) if yer.get("araba", True) else []
                    kayitlar = {}
                    for hy in hy_idler:
                        k = oneri.hat_kaydi(kovalar.get(f"hat_{hy}"), profiller.get(f"hat_{hy}_{gun}_{dilim[:2]}"), gun, dilim, oranlar[hy])
                        if k:
                            kayitlar[hy] = k
                    an = _an(cfg, gun, dilim)
                    otob = oneri.otobus_secenekleri(yapi, kayitlar, lambda hy: aralik.bekleme_sn(araliklar.get(hy), an))
                    kovalar_belge[dilim] = {"araba": araba, "otobus": otob}
                y.oneri_yaz(f"{rota}_{gun}", oneri.belge(yer["id"], yon, gun, kovalar_belge, guncelleme))
                adet += 1
    return adet


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--tarih", help="İşlenecek gün YYYY-MM-DD; boşsa dün")
    p.add_argument("--profil-yok", action="store_true", help="TomTom profil sorgularını atla")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    cfg = ayarlar()
    simdi = C.simdi(cfg)
    tarih = args.tarih or (simdi.date() - timedelta(days=1)).isoformat()
    y = Yukleyici(cfg)
    eshot.statik_indir(cfg.get("statik_guncelleme_gun", 7))
    hazir = otobus.hazirla(cfg)
    meta = y.meta_oku()
    islenen = meta.get("islenen_tarihler") or []
    if tarih in islenen:
        log.info(f"{tarih} daha önce işlendi, kova/aralık eklenmiyor")
        kovalar, araliklar = y.kovalari_oku(), y.araliklari_oku()
    else:
        kovalar = kovalari_guncelle(y, tarih)
        try:
            araliklar = araliklari_guncelle(y, tarih, hazir)
        except Exception as e:
            araliklar = y.araliklari_oku()
            log.warning(f"Sefer aralığı güncellenemedi: {hata_metni(e)}")
        y.meta_yaz({"islenen_tarihler": (islenen + [tarih])[-60:]})
    bugun = (date.fromisoformat(tarih) + timedelta(days=1)).isoformat()
    if not args.profil_yok and meta.get("profil_tarihi") != bugun:
        profili_topla(y, cfg, hazir, date.fromisoformat(bugun))
        y.meta_yaz({"profil_tarihi": bugun})
    adet = onerileri_uret(y, cfg, hazir, kovalar, araliklar, C.iso(simdi))
    log.info(f"{adet} öneri belgesi yazıldı")
    return 0


if __name__ == "__main__":
    sys.exit(main())
