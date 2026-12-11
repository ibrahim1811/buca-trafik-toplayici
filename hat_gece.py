import argparse
import gzip
import json
import logging
import sys
from datetime import timedelta

import eshot_genel
from bulut import ayarlar
from collector import arsiv, eshot, hat_tablo, otobus
from collector import config as C
from collector.firestore import Yukleyici

log = logging.getLogger("toplayici")
KLASOR = C.KOK / "data" / "hat_gece"


def mevcut_oku() -> dict:
    if arsiv.indir("hat-guncel", "hatlar.json.gz", KLASOR) and (KLASOR / "hatlar.json.gz").exists():
        return json.loads(gzip.decompress((KLASOR / "hatlar.json.gz").read_bytes()))
    return {}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--tarih", help="İşlenecek gün YYYY-MM-DD; boşsa dün")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    cfg = ayarlar()
    tarih = args.tarih or (C.simdi(cfg).date() - timedelta(days=1)).isoformat()
    KLASOR.mkdir(parents=True, exist_ok=True)
    turlar = eshot_genel.gunu_yukle(KLASOR, tarih)
    if not turlar:
        log.info(f"{tarih}: ESHOT genel verisi yok")
        return 0
    kayitlar = eshot_genel.konum_kayitlari(turlar, cfg["saat_dilimi"])
    eshot.statik_indir(cfg.get("statik_guncelleme_gun", 7))
    hazir = otobus.hazirla({**cfg, "hatlar": eshot_genel.tum_hatlar()})
    yeni = hat_tablo.hesapla(hazir, kayitlar)
    log.info(f"{tarih}: {len(kayitlar)} konum kaydı, {len(hazir)} hat-yön, {len(yeni)} hat-yönde ölçüm")
    mevcut = mevcut_oku()
    y = Yukleyici(cfg)
    degisen = 0
    for hy in hazir:
        eski = mevcut.get(hy["id"])
        doc = hat_tablo.birlestir(eski, hy, yeni.get(hy["id"], {}), tarih)
        if doc is eski:
            continue
        mevcut[hy["id"]] = doc
        if hy["id"] in yeni:
            y.belge_yaz("trafik_hat", hy["id"], doc)
            degisen += 1
    dosya = KLASOR / "hatlar.json.gz"
    dosya.write_bytes(gzip.compress(json.dumps(mevcut, ensure_ascii=False, separators=(",", ":")).encode()))
    arsiv.yukle("hat-guncel", [dosya])
    log.info(f"Hat tablosu: {degisen} hat-yön Firestore'a yazıldı, toplam {len(mevcut)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
