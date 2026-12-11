import argparse
import logging
import sys
from datetime import timedelta
from pathlib import Path

import numpy as np

from bulut import ayarlar
from collector import arsiv, ilce
from collector import config as C
from collector.firestore import Yukleyici
from collector.karo import HucreKaydi

log = logging.getLogger("toplayici")
KLASOR = C.KOK / "data" / "karo_gece"


def gunu_yukle(klasor: Path, tarih: str) -> dict[str, np.ndarray]:
    hedef = klasor / tarih
    if not arsiv.indir(f"karo-{tarih}", "*.npz", hedef):
        return {}
    sonuc = {}
    for dosya in sorted(hedef.glob("*.npz")):
        with np.load(dosya) as d:
            for k in d.files:
                sonuc[k[1:]] = d[k]
    return sonuc


def serbest_oku(yol: Path) -> tuple[np.ndarray | None, str]:
    if not yol.exists():
        return None, ""
    with np.load(yol) as d:
        return d["serbest"], str(d["tarih"])


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--tarih", help="İşlenecek gün YYYY-MM-DD; boşsa dün")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    cfg = ayarlar()
    tarih = args.tarih or (C.simdi(cfg).date() - timedelta(days=1)).isoformat()
    KLASOR.mkdir(parents=True, exist_ok=True)
    if not arsiv.indir("karo-hucreler", "*", KLASOR):
        log.warning("Hücre kaydı yok, çıkılıyor")
        return 0
    kayit = HucreKaydi.yukle(KLASOR / "hucreler.npz")
    goruntuler = gunu_yukle(KLASOR, tarih)
    log.info(f"{tarih}: {len(goruntuler)} karo görüntüsü, {len(kayit)} hücre")
    if not goruntuler:
        return 0
    serbest, son = serbest_oku(KLASOR / "serbest.npz")
    if tarih > son:
        serbest = ilce.serbest_guncelle(serbest, list(goruntuler.values()), len(kayit))
        with open(KLASOR / "serbest.npz", "wb") as f:
            np.savez_compressed(f, serbest=serbest, tarih=np.array(tarih))
        arsiv.yukle("karo-hucreler", [KLASOR / "serbest.npz"])
    else:
        serbest = np.concatenate([serbest, np.zeros(max(0, len(kayit) - len(serbest)), dtype=np.float32)])
    ozet = ilce.ozet(goruntuler, serbest, np.array(kayit.enlem), np.array(kayit.boylam))
    Yukleyici(cfg).belge_yaz("trafik_ilce", tarih, {"tarih": tarih, "ilceler": ozet, "guncelleme": C.iso(C.simdi(cfg))})
    log.info(f"İlçe özeti yazıldı: {len(ozet)} ilçe")
    return 0


if __name__ == "__main__":
    sys.exit(main())
