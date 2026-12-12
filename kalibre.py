"""Gece çalışır: bir günün ESHOT konumlarından gerçek bölüm sürelerini ölçer, kalibrasyon çarpanlarını günceller."""
import argparse
import logging
import sys
from datetime import timedelta

from bulut import ayarlar
from collector import config as C
from collector import eshot, kalibrasyon, otobus
from collector.firestore import Yukleyici

log = logging.getLogger("toplayici")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tarih", help="YYYY-MM-DD; boşsa dün")
    p.add_argument("--kuru", action="store_true", help="Firestore'a yazmadan sadece raporla")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    C.klasorleri_olustur()
    cfg = ayarlar()
    tarih = args.tarih or (C.simdi(cfg).date() - timedelta(days=1)).isoformat()
    y = Yukleyici(cfg)
    eshot.statik_indir(cfg.get("statik_guncelleme_gun", 7))
    hazir = otobus.hazirla(cfg)
    konum, hat_sure = y.gun_oku(tarih)
    log.info(f"{tarih}: {len(konum)} ESHOT konum kaydı, {len(hat_sure)} TomTom hat kaydı")
    orn = kalibrasyon.ornekler(hazir, konum, hat_sure, cfg)
    mevcut = y.kalibrasyonlari_oku()
    for hy in hazir:
        kv = orn.get(hy["id"])
        if not kv:
            otobus_sayi, hareketli = kalibrasyon.hareket_ozeti(hy["hat"], konum)
            neden = ("konum kaydı yok" if not otobus_sayi else
                     f"{otobus_sayi} otobüsün hiçbiri hareket etmiyor (garajda ya da donmuş konum)" if not hareketli else
                     f"{hareketli}/{otobus_sayi} otobüs hareketli ama güzergaha oturan sefer yok")
            log.info(f"{hy['id']}: ölçüm yok — {neden}; ortak çarpan kullanılacak")
            continue
        adet = sum(len(v) for b in kv.values() for v in b.values())
        doc = kalibrasyon.guncelle(mevcut.get(hy["id"]), hy, kv, tarih)
        genel = doc["kovalar"].get("genel", {})
        log.info(f"{hy['id']}: {adet} ölçüm · bölüm çarpanları " + ", ".join(f"{b}:{v['f']}" for b, v in sorted(genel.items(), key=lambda x: int(x[0]))))
        if not args.kuru:
            y.kalibrasyon_yaz(hy["id"], doc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
