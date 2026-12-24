"""GitHub Actions'ta arayüzsüz çalışan toplayıcı. Bir sonraki blok sınırına kadar toplar, Firestore'a yazar ve çıkar."""
import argparse
import json
import logging
import os
import sys
import threading
import time
from datetime import timedelta

from collector import config as C
from collector import eshot, kalibrasyon, karo, otobus, pano, profil, tomtom, yerler, yol
from collector.firestore import FirestoreSayacDeposu, Yukleyici
from collector.http import LimitHatasi, hata_metni
from collector.zamanlama import butce_izni, calisma_saatinde, sonraki_hizali
from collector.zamanlama import tomtom_izni as tomtom_butce_izni

log = logging.getLogger("toplayici")


def ayarlar() -> dict:
    cfg = json.loads(json.dumps(C.VARSAYILAN))
    ek = os.getenv("TOPLAYICI_CONFIG", "").strip()
    if ek:
        cfg = C._birlestir(cfg, json.loads(ek))
    cfg["eshot_web_kullan"] = False
    gun = cfg.get("kota_gun") or 31
    for limit, kota in (("tomtom_gunluk_limit", "tomtom_aylik_kota"), ("karo_gunluk_limit", "karo_aylik_kota")):
        if cfg.get(kota):
            cfg[limit] = min(cfg.get(limit) or 10**9, cfg[kota] // gun)
    return cfg


def eshot_turu(cfg: dict, ts: str) -> tuple[dict, dict, list]:
    konumlar, kayitlar = {}, []
    for hat in cfg["hatlar"]:
        try:
            otobusler, _ = eshot.hat_konumlari(hat)
            konumlar[hat] = {"otobusler": otobusler}
            kayitlar.append({"ts": ts, "hat": hat, "otobusler": otobusler})
        except Exception as e:
            konumlar[hat] = {"hata": hata_metni(e)}
            kayitlar.append({"ts": ts, "hat": hat, "hata": hata_metni(e)})
            log.warning(f"Hat {hat}: {hata_metni(e)}")
    duraklar = {}
    for durak in cfg.get("ev_duraklari", []) if cfg.get("eshot_canli") else []:
        durak_id = str(durak["durak_id"])
        try:
            otobusler, _ = eshot.durak_yaklasanlar(int(durak_id))
            duraklar[durak_id] = {"otobusler": otobusler}
        except Exception as e:
            duraklar[durak_id] = {"hata": hata_metni(e)}
    return konumlar, duraklar, kayitlar


def tomtom_turu(cfg: dict, sayac: tomtom.Sayac, ts: str, yollar: dict) -> list:
    tomtom.tur_baslat()
    kayitlar = []
    rotalar = []
    for rota in yerler.araba_rotalari(cfg):
        if rota["a"]["enlem"] is None or rota["b"]["enlem"] is None:
            log.warning(f"{rota['id']}: koordinat eksik, atlandı")
            continue
        rotalar.append(rota)
    for i, rota in enumerate(rotalar):
        try:
            alternatifler = tomtom.rota_alternatifleri(sayac, rota["a"], rota["b"])
            kayitlar += yol.araba_kayitlari(rota, ts, alternatifler, cfg["esikler"], yollar)
        except LimitHatasi:
            kayitlar += [{"ts": ts, "rota": r["id"], "hata": "limit"} for r in rotalar[i:]]
            sayac.tur_birakildi()
            log.warning("TomTom 429: araç turu bırakıldı")
            break
        except Exception as e:
            kayitlar.append({"ts": ts, "rota": rota["id"], "hata": hata_metni(e)})
            log.warning(f"TomTom {rota['id']}: {hata_metni(e)}")
    return kayitlar


def statik_kontrol(cfg: dict, yukleyici: Yukleyici):
    if yukleyici.statik_guncel_mi(cfg.get("statik_guncelleme_gun", 7)):
        return
    eshot.statik_indir(zorla=True)
    yukleyici.statik_yaz(eshot.hatlar_statik_olustur(cfg["hatlar"]))
    log.info("Statik hat verisi Firestore'a yazıldı")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--blok-dk", type=int, default=30, help="Bir çalışmanın kapsadığı süre")
    p.add_argument("--en-az-dk", type=int, default=3)
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    C.klasorleri_olustur()
    cfg = ayarlar()

    an = C.simdi(cfg)
    bitis = sonraki_hizali(an, args.blok_dk) - timedelta(seconds=20)
    if (bitis - an).total_seconds() < args.en_az_dk * 60:
        bitis += timedelta(minutes=args.blok_dk)
    if not calisma_saatinde(an, cfg):
        log.info(f"Çalışma saatleri dışında, istek yok; {C.iso(bitis)} bekleniyor")
        time.sleep(max(0, (bitis - an).total_seconds()))
        return 0
    log.info(f"Toplama {C.iso(an)} — {C.iso(bitis)} arası")

    yukleyici = Yukleyici(cfg)
    sayac = tomtom.Sayac(cfg, FirestoreSayacDeposu(yukleyici.db))
    try:
        yollar = yukleyici.yollar_oku()
    except Exception as e:
        yollar = {}
        log.warning(f"Yol listesi okunamadı: {hata_metni(e)}")

    try:
        statik_kontrol(cfg, yukleyici)
    except Exception as e:
        log.warning(f"Statik veri güncellenemedi: {hata_metni(e)}")

    eshot.statik_indir(cfg.get("statik_guncelleme_gun", 7))
    hazir = otobus.hazirla(cfg)
    try:
        kalibrasyonlar = yukleyici.kalibrasyonlari_oku()
    except Exception as e:
        kalibrasyonlar = {}
        log.warning(f"Kalibrasyon okunamadı, çarpan 1.0: {hata_metni(e)}")
    kalibrasyonlar, ortaklar = kalibrasyon.ortak_tamamla(kalibrasyonlar, [hy["id"] for hy in hazir])
    log.info(f"{len(hazir)} hat-yön güzergahı hazır, {len(kalibrasyonlar) - len(ortaklar)} kalibrasyon yüklendi"
             + (f", ortak çarpan: {', '.join(ortaklar)}" if ortaklar else ""))

    hatalar: dict[str, int] = {}

    def guvenli(ad, fn, *arg):
        try:
            fn(*arg)
        except Exception as e:
            hatalar[ad] = hatalar.get(ad, 0) + 1
            log.error(f"Firestore {ad} yazılamadı: {hata_metni(e)}")

    gece_payi = profil.gece_sorgu_sayisi(cfg, hazir, an.date())

    def tomtom_izni(aralik_dk):
        if tomtom_butce_izni(sayac.durum()["gunluk"], cfg["tomtom_gunluk_limit"], gece_payi, an, cfg, aralik_dk):
            return True
        log.info(f"TomTom günlük bütçesi bu saate kadar kullanıldı ({sayac.durum()['gunluk']}/{cfg['tomtom_gunluk_limit']}), tur atlandı")
        return False

    def ilk_slot(aralik_dk):
        sonraki = sonraki_hizali(an, aralik_dk)
        return sonraki if (sonraki - an).total_seconds() < 120 else an.replace(second=0, microsecond=0)

    tomtom_slot = ilk_slot(cfg["tomtom_aralik_dk"])
    otobus_slot = ilk_slot(cfg["otobus_aralik_dk"])
    karo_oturum = karo.KaroOturumu(C.KOK / "data" / "karo_calisma", FirestoreSayacDeposu(yukleyici.db), cfg.get("karo_gunluk_limit", 45000))
    try:
        karo_acik = cfg.get("karo_topla", True) and karo_oturum.baslat(an.date().isoformat())
    except Exception as e:
        karo_acik = False
        log.error(f"Karo oturumu başlatılamadı: {hata_metni(e)}")
    karo_is = None
    if karo_acik and cfg.get("pano_yaz", True):
        panocu = pano.Pano(C.KOK / "data" / "karo_calisma", yukleyici)
        karo_oturum.tur_sonrasi = panocu.tur

    def karo_tur(hhmm):
        try:
            karo_oturum.tur(hhmm, os.environ["TOMTOM_API_KEY"])
        except Exception as e:
            hatalar["karo"] = hatalar.get("karo", 0) + 1
            log.error(f"Karo turu başarısız: {hata_metni(e)}")
    karo_slot = ilk_slot(cfg.get("karo_aralik_dk", 15)) if karo_acik else bitis
    eshot_slot = an.replace(second=0, microsecond=0)
    eshot_acik = cfg.get("eshot_canli", False) or cfg.get("kalibrasyon_topla", True)
    if not eshot_acik:
        eshot_slot = bitis
    while True:
        an = C.simdi(cfg)
        if an >= bitis:
            break
        if not calisma_saatinde(an, cfg):
            log.info("Çalışma saatleri dışında, çıkılıyor")
            break
        if an >= tomtom_slot and not tomtom_izni(cfg["tomtom_aralik_dk"]):
            tomtom_slot = sonraki_hizali(an, cfg["tomtom_aralik_dk"])
        if an >= otobus_slot and not tomtom_izni(cfg["otobus_aralik_dk"]):
            otobus_slot = sonraki_hizali(an, cfg["otobus_aralik_dk"])
        if an >= tomtom_slot:
            ts = C.iso(tomtom_slot)
            kayitlar = tomtom_turu(cfg, sayac, ts, yollar)
            for k in kayitlar:
                guvenli("tomtom", yukleyici.tomtom_yaz, k)
            guvenli("yollar", yukleyici.yollar_yaz, yollar)
            guvenli("özet", yukleyici.ozet_guncelle, ts[:10], [k for k in kayitlar if k.get("alternatif", 0) == 0], [])
            guvenli("pano rota", pano.seri_ekle, yukleyici, "rotalar", ts[:10], pano.rota_noktalari(kayitlar))
            log.info("Araç: " + ", ".join(f"{k['rota']} {round(k['su_an_sn'] / 60)} dk" if "su_an_sn" in k else f"{k['rota']} HATA" for k in kayitlar))
            tomtom_slot = sonraki_hizali(an, cfg["tomtom_aralik_dk"])
        if an >= otobus_slot:
            kayitlar = otobus.tur(cfg, sayac, hazir, otobus_slot, kalibrasyonlar)
            for k in kayitlar:
                guvenli("hat", yukleyici.hat_yaz, k)
            guvenli("özet", yukleyici.ozet_guncelle, C.iso(otobus_slot)[:10], [], [], kayitlar)
            guvenli("pano hat", pano.seri_ekle, yukleyici, "hatlar", C.iso(otobus_slot)[:10], *pano.hat_noktalari(kayitlar))
            log.info("Otobüs: " + ", ".join(f"{k['id']} {round(k['otobus']['su_an_sn'] / 60)} dk (×{k['kalibrasyon']['carpan']})" if "otobus" in k else f"{k['id']} HATA" for k in kayitlar))
            otobus_slot = sonraki_hizali(an, cfg["otobus_aralik_dk"])
        if karo_acik and an >= karo_slot:
            karo_aralik = cfg.get("karo_aralik_dk", 15)
            if not butce_izni(karo_oturum._kullanilan(), cfg["karo_gunluk_limit"], an, cfg, karo_aralik):
                log.info(f"Karo günlük bütçesi bu saate kadar kullanıldı (limit {cfg['karo_gunluk_limit']}), tur atlandı")
            elif karo_is is None or not karo_is.is_alive():
                karo_is = threading.Thread(target=karo_tur, args=(karo_slot.strftime("%H%M"),), daemon=True)
                karo_is.start()
            else:
                log.warning("Önceki karo turu sürüyor, bu tur atlandı")
            karo_slot = sonraki_hizali(an, cfg.get("karo_aralik_dk", 15))
        if eshot_acik and an >= eshot_slot:
            ts = C.iso(eshot_slot)
            konumlar, duraklar, kayitlar = eshot_turu(cfg, ts)
            guvenli("eshot", yukleyici.eshot_yaz, ts, konumlar, duraklar)
            guvenli("özet", yukleyici.ozet_guncelle, ts[:10], [], kayitlar)
            eshot_slot = sonraki_hizali(an, cfg["eshot_aralik_dk"])
        bekle = (min(tomtom_slot, otobus_slot, eshot_slot, karo_slot, bitis) - C.simdi(cfg)).total_seconds()
        if bekle > 0:
            time.sleep(bekle)

    if karo_acik:
        if karo_is is not None:
            karo_is.join(timeout=600)
            if karo_is.is_alive():
                log.error("Karo turu 10 dk'da bitmedi; tamamlanan turlar yükleniyor")
        karo_oturum.bitir(an.date().isoformat())
    log.info(f"Bitti. TomTom bugün: {sayac.durum()['gunluk']}/{cfg['tomtom_gunluk_limit']} istek")
    hata_raporu(hatalar, cfg.get("yazma_hata_esigi", 3))
    return 0


def hata_raporu(hatalar: dict, esik: int) -> bool:
    toplam = sum(hatalar.values())
    asildi = toplam >= esik
    if toplam:
        log.error("Yazma hataları: " + ", ".join(f"{k}={v}" for k, v in hatalar.items()) + (" (eşik aşıldı)" if asildi else ""))
    cikti = os.getenv("GITHUB_OUTPUT")
    if cikti:
        with open(cikti, "a", encoding="utf-8") as f:
            f.write(f"yazma_hatasi={toplam}\nhata_esigi_asildi={'true' if asildi else 'false'}\n")
    return asildi


if __name__ == "__main__":
    sys.exit(main())
