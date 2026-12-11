import argparse
import logging
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from bulut import ayarlar
from collector import ag, arsiv, hiz, ilce, yerler, yonlendirme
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


def kalibre_et(y, cfg: dict, a, tablo: np.ndarray, tarih: str) -> None:
    from datetime import datetime
    try:
        kayitlar = y.gun_tomtom_oku(tarih)
        rotalar = {r["id"]: r for r in yerler.araba_rotalari(cfg)}
    except Exception as e:
        log.warning(f"Kalibrasyon verisi okunamadı: {e}")
        return
    secilen = {}
    for k in kayitlar:
        if k.get("alternatif", 0) == 0 and k.get("su_an_sn") and k.get("rota") in rotalar:
            secilen.setdefault((k["rota"], k["ts"][11:13]), k)
    ornekler = []
    for (rid, _), k in secilen.items():
        r = rotalar[rid]
        sonuc = yonlendirme.rota(a, tablo, (r["a"]["enlem"], r["a"]["boylam"]), (r["b"]["enlem"], r["b"]["boylam"]),
                                 datetime.fromisoformat(k["ts"]), "hizli")
        if sonuc and sonuc["sure_sn"] > 0:
            ornekler.append((k["su_an_sn"] / sonuc["sure_sn"], sonuc["sinif_sn"]))
    yol = KLASOR / "katsayi.npz"
    eski = None
    if yol.exists():
        with np.load(yol) as d:
            eski = d["katsayi"]
    katsayi = hiz.kalibrasyon(ornekler, eski)
    with open(yol, "wb") as f:
        np.savez_compressed(f, katsayi=katsayi, tarih=np.array(tarih), n=np.array(len(ornekler)))
    arsiv.yukle("hiz-guncel", [yol])
    log.info(f"Kalibrasyon: {len(ornekler)} örnek, katsayı {np.round(katsayi, 2).tolist()}")


def hiz_tablosu(y, cfg: dict, kayit: HucreKaydi, goruntuler: dict, tarih: str, guncelleme: str) -> None:
    if not (KLASOR / "ag.npz").exists() and not arsiv.indir("ag-v1", "ag.npz", KLASOR):
        log.warning("Yol ağı (ag-v1) yok, hız tablosu atlandı")
        return
    a = ag.yukle(KLASOR / "ag.npz")
    eslesme = hiz.eslestir(a, np.array(kayit.enlem), np.array(kayit.boylam))
    log.info(f"Hücre→kenar: {(eslesme >= 0).sum()}/{len(eslesme)} eşleşti, {len(np.unique(eslesme[eslesme >= 0]))} kenar")
    tablo, tarihler = None, []
    if arsiv.indir("hiz-guncel", "*.npz", KLASOR) and (KLASOR / "tablo.npz").exists():
        with np.load(KLASOR / "tablo.npz") as d:
            if d["tablo"].shape[0] == len(a.kenar_u):
                tablo, tarihler = d["tablo"].copy(), d["tarihler"].tolist()
    if tablo is None:
        tablo = np.zeros((len(a.kenar_u), 7, hiz.DILIM), dtype=np.uint8)
    gun = date.fromisoformat(tarih).isoweekday() - 1
    if tarih not in tarihler:
        hiz.tablo_guncelle(tablo, gun, goruntuler, eslesme)
        tarihler = (tarihler + [tarih])[-120:]
        with open(KLASOR / "tablo.npz", "wb") as f:
            np.savez_compressed(f, tablo=tablo, tarihler=np.array(tarihler, dtype=str))
        arsiv.yukle("hiz-guncel", [KLASOR / "tablo.npz"])
        kalibre_et(y, cfg, a, tablo, tarih)
    parcalar = hiz.parcalar(tablo, gun)
    for i, p in enumerate(parcalar):
        y.belge_yaz("trafik_hiz", f"{gun + 1}_{i}", {"gun": gun + 1, "parca": i, "toplam": len(parcalar), "veri": p,
                                                       "kenar_sayisi": len(a.kenar_u), "dilim": hiz.DILIM, "ag": "ag-v1",
                                                       "guncelleme": guncelleme})
    log.info(f"Hız tablosu: gün {gun + 1}, {len(parcalar)} parça yazıldı")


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
    kayit = HucreKaydi.yukle_klasor(KLASOR)
    if not len(kayit):
        log.error("Hücre kaydı boş/okunamadı, çıkılıyor")
        return 1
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
    y = Yukleyici(cfg)
    guncelleme = C.iso(C.simdi(cfg))
    y.belge_yaz("trafik_ilce", tarih, {"tarih": tarih, "ilceler": ozet, "guncelleme": guncelleme})
    log.info(f"İlçe özeti yazıldı: {len(ozet)} ilçe")
    hiz_tablosu(y, cfg, kayit, goruntuler, tarih, guncelleme)
    return 0


if __name__ == "__main__":
    sys.exit(main())
