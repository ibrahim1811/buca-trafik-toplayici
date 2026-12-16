import argparse
import gzip
import json
import logging
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from bulut import ayarlar
from collector import arsiv, eshot
from collector import config as C
from collector.http import hata_metni
from collector.zamanlama import calisma_saatinde, sonraki_hizali

log = logging.getLogger("toplayici")
KLASOR = C.KOK / "data" / "eshot_genel"
ARALIK_SN = 8.0
GRUP_BOYU = 40
ENGEL_ESIGI = 3
ENGEL_KODLARI = ("HTTP 401", "HTTP 403", "HTTP 429")
GERI_CEKILME_SN = 120
HATA_ESIGI = 10


def tum_hatlar() -> list[str]:
    return sorted({r["HAT_NO"].strip() for r in eshot.tablo("hatlar") if r.get("HAT_NO", "").strip()},
                  key=lambda h: (len(h), h))


def grup(hatlar: list[str], an: datetime) -> list[str]:
    n = max(1, -(-len(hatlar) // GRUP_BOYU))
    sira = (an.toordinal() + an.hour) % n
    return hatlar[sira::n]


def acilisi_bekle(an: datetime, bitis: datetime, cfg: dict, simdi_fn=C.simdi, bekle_fn=time.sleep) -> datetime | None:
    if not calisma_saatinde(an, cfg) and not calisma_saatinde(bitis, cfg):
        return None
    while not calisma_saatinde(an, cfg) and an < bitis:
        bekle_fn(5)
        an = simdi_fn(cfg)
    return an


def topla(hatlar: list[str], bitis: float, simdi_fn=time.time, konum_fn=eshot.hat_konumlari,
          bekle_fn=time.sleep, aralik_sn: float = ARALIK_SN, tur_fn=None) -> list[dict]:
    turlar = []
    ardisik = engel = 0
    while simdi_fn() < bitis:
        tur = {"bas": int(simdi_fn()), "hatlar": {}}
        for hat in hatlar:
            if simdi_fn() >= bitis:
                break
            t0 = simdi_fn()
            try:
                otobusler, _ = konum_fn(hat)
                ardisik = engel = 0
                if otobusler:
                    tur["hatlar"][hat] = {"t": int(t0), "o": [[b["otobus_id"], round(b["enlem"], 5), round(b["boylam"], 5), b.get("yon")] for b in otobusler]}
            except Exception as e:
                tur["hata"] = tur.get("hata", 0) + 1
                log.debug(f"{hat}: {hata_metni(e)}")
                if any(k in str(e) for k in ENGEL_KODLARI):
                    engel += 1
                    if engel >= ENGEL_ESIGI:
                        sure = min(GERI_CEKILME_SN, max(0.0, bitis - simdi_fn()))
                        log.warning(f"İZTEK erişimi reddediyor ({hata_metni(e)}); {round(sure)} sn sonra tek istekle yeniden denenecek")
                        bekle_fn(sure)
                        engel = ENGEL_ESIGI - 1
                        ardisik = 0
                        continue
                if isinstance(e, eshot.EshotHatasi):
                    ardisik = 0
                else:
                    ardisik += 1
                if ardisik >= HATA_ESIGI:
                    sure = min(GERI_CEKILME_SN, max(0.0, bitis - simdi_fn()))
                    log.warning(f"İZTEK {ardisik} ardışık hata ({hata_metni(e)}); {round(sure)} sn bekleniyor")
                    bekle_fn(sure)
                    ardisik = 0
            kalan = aralik_sn - (simdi_fn() - t0)
            if kalan > 0:
                bekle_fn(kalan)
        turlar.append(tur)
        if tur_fn and tur["hatlar"]:
            try:
                tur_fn(tur)
            except Exception as e:
                log.warning(f"Tur sonrası işlem başarısız: {hata_metni(e)}")
        log.info(f"Tur: {tur.get('hata', 0)} hata, {len(tur['hatlar'])} hatta otobüs, {sum(len(h['o']) for h in tur['hatlar'].values())} konum")
    return turlar


def konum_kayitlari(turlar: list[dict], saat_dilimi: str) -> list[dict]:
    tz = ZoneInfo(saat_dilimi)
    sonuc = []
    for tur in turlar:
        for hat, h in tur["hatlar"].items():
            sonuc.append({"hat": hat, "ts": datetime.fromtimestamp(h["t"], tz).isoformat(),
                          "otobusler": [{"otobus_id": o[0], "enlem": o[1], "boylam": o[2], "yon": o[3]} for o in h["o"]]})
    return sonuc


def kaydet(turlar: list[dict], klasor: Path, tarih: str, hhmm: str) -> None:
    klasor.mkdir(parents=True, exist_ok=True)
    dosya = klasor / f"{hhmm}.json.gz"
    dosya.write_bytes(gzip.compress(json.dumps(turlar, separators=(",", ":")).encode()))
    arsiv.yukle(f"eshot-{tarih}", [dosya])


def gunu_yukle(klasor: Path, tarih: str) -> list[dict]:
    hedef = klasor / tarih
    if not arsiv.indir(f"eshot-{tarih}", "*.json.gz", hedef):
        return []
    turlar = []
    for f in sorted(hedef.glob("*.json.gz")):
        turlar.extend(json.loads(gzip.decompress(f.read_bytes())))
    return turlar


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--blok-dk", type=int, default=60)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    cfg = ayarlar()
    an = C.simdi(cfg)
    bitis = sonraki_hizali(an, args.blok_dk) - timedelta(seconds=30)
    if (bitis - an).total_seconds() < 10 * 60:
        bitis += timedelta(minutes=args.blok_dk)
    baslangic = acilisi_bekle(an, bitis, cfg)
    if baslangic is None:
        log.info("Çalışma saatleri dışında; bekleniyor")
        time.sleep(max(0, (bitis - an).total_seconds()))
        return 0
    an = baslangic
    eshot.statik_indir(cfg.get("statik_guncelleme_gun", 7))
    hatlar = grup(tum_hatlar(), bitis)
    log.info(f"{len(hatlar)} hatlık grup ({', '.join(hatlar[:5])}…), {C.iso(bitis)}'e kadar")
    tur_fn = None
    if cfg.get("pano_yaz", True):
        try:
            from collector.firestore import Yukleyici
            from collector.pano import KOL, DonmusSuzgec, otobus_belgesi
            y = Yukleyici(cfg)
            suzgec = DonmusSuzgec()
            tur_fn = lambda tur: y.belge_yaz(KOL, "otobus", otobus_belgesi(tur, C.iso(C.simdi(cfg)), suzgec))
        except Exception as e:
            log.warning(f"Firestore bağlanamadı, pano otobüsleri yazılmayacak: {hata_metni(e)}")
    turlar = topla(hatlar, bitis.timestamp(), tur_fn=tur_fn)
    if turlar:
        kaydet(turlar, KLASOR, an.date().isoformat(), an.strftime("%H%M"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
