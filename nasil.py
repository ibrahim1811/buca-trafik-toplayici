import argparse
import logging
import re
import sys
from datetime import date, datetime, time

import numpy as np

from collector import ag, arsiv, tomtom
from collector import config as C
from collector import yonlendirme as Y

log = logging.getLogger("toplayici")
KLASOR = C.KOK / "data" / "karo_gece"
AMACLAR = {"hizli": "En hızlı", "kisa": "En kısa", "az_trafik": "En az trafik"}


def _adres(cfg: dict, metin: str) -> dict | None:
    from collector.firestore import FirestoreSayacDeposu, Yukleyici
    try:
        depo = FirestoreSayacDeposu(Yukleyici(cfg).db)
    except Exception:
        depo = None
    return tomtom.geocode(tomtom.Sayac(cfg, depo), f"{metin}, İzmir")


def yer_coz(cfg: dict, metin: str) -> tuple[float, float]:
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", metin)
    if m:
        return float(m.group(1)), float(m.group(2))
    anahtar = metin.strip().lower()
    for ad, k in cfg.get("konumlar", {}).items():
        if ad.lower() == anahtar:
            return k["enlem"], k["boylam"]
    for y in cfg.get("yerler", []):
        if y["id"].lower() == anahtar:
            return y["enlem"], y["boylam"]
    a = _adres(cfg, metin)
    if not a:
        raise ValueError(f"Yer bulunamadı: {metin}")
    log.info(f"{metin} → {a.get('bulunan_adres')}")
    return a["enlem"], a["boylam"]


def farkli(rotalar: list[dict]) -> list[dict]:
    gorulen, sonuc = set(), []
    for r in rotalar:
        k = tuple(r["kenarlar"])
        if k not in gorulen:
            gorulen.add(k)
            sonuc.append(r)
    return sonuc


def veri_yukle(guncelle: bool = False):
    KLASOR.mkdir(parents=True, exist_ok=True)
    if not (KLASOR / "ag.npz").exists():
        arsiv.indir("ag-v1", "ag.npz", KLASOR)
    if guncelle or not (KLASOR / "tablo.npz").exists():
        arsiv.indir("hiz-guncel", "*.npz", KLASOR)
    a = ag.yukle(KLASOR / "ag.npz")
    tablo = np.zeros((len(a.kenar_u), 7, 36), dtype=np.uint8)
    if (KLASOR / "tablo.npz").exists():
        with np.load(KLASOR / "tablo.npz") as d:
            if d["tablo"].shape[0] == len(a.kenar_u):
                tablo = d["tablo"]
    katsayi = None
    if (KLASOR / "katsayi.npz").exists():
        with np.load(KLASOR / "katsayi.npz") as d:
            katsayi = d["katsayi"]
    return a, tablo, katsayi


def _dk(sn: float) -> str:
    return f"{round(sn / 60)} dk"


def main() -> int:
    p = argparse.ArgumentParser(description="İzmir içi A→B: araba rotası ve en iyi çıkış saati")
    p.add_argument("nereden")
    p.add_argument("nereye")
    p.add_argument("--tarih", help="YYYY-MM-DD (boş = bugün)")
    p.add_argument("--saat", help="HH:MM (boş = şimdi)")
    p.add_argument("--cikis", action="store_true", help="Günün en iyi çıkış saatlerini de hesapla")
    p.add_argument("--otobus", action="store_true", help="Otobüs seçeneklerini de göster")
    p.add_argument("--guncelle", action="store_true", help="Hız tablosunu yeniden indir")
    args = p.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    import os
    from bulut import ayarlar
    cfg = ayarlar() if os.getenv("TOPLAYICI_CONFIG") or not C.CONFIG_YOLU.exists() else C.yukle()
    cfg["eshot_web_kullan"] = False
    bas, bit = yer_coz(cfg, args.nereden), yer_coz(cfg, args.nereye)
    simdi = C.simdi(cfg)
    gun = date.fromisoformat(args.tarih) if args.tarih else simdi.date()
    saat = time.fromisoformat(args.saat) if args.saat else simdi.time().replace(second=0, microsecond=0)
    kalkis = datetime.combine(gun, saat, Y.TZ)
    a, tablo, katsayi = veri_yukle(args.guncelle)
    print(f"\n🚗 {args.nereden} → {args.nereye}  ({kalkis:%d.%m.%Y %a %H:%M})")
    rotalar = [r for r in (Y.rota(a, tablo, bas, bit, kalkis, amac, katsayi) for amac in AMACLAR) if r]
    if not rotalar:
        print("  Rota bulunamadı.")
        return 1
    for r in farkli(rotalar):
        print(f"  {AMACLAR[r['amac']]:<13} {_dk(r['sure_sn']):>6}  {r['mesafe_m'] / 1000:.1f} km  varış {r['varis'][11:16]}  — {r['etiket']}")
    if args.cikis:
        e = Y.en_iyi_cikis(a, tablo, bas, bit, gun, "hizli", katsayi)
        print("\n⏰ En iyi çıkış saatleri: " + ", ".join(f"{x['saat']} ({_dk(x['sure_sn'])})" for x in e["en_iyi"]))
        print("   " + "  ".join(f"{x['saat']} {round(x['sure_sn'] / 60)}" for x in e["dilimler"]))
    if args.otobus:
        from collector import otobus_ag
        print()
        otobus_ag.yazdir(cfg, bas, bit, kalkis)
    return 0


if __name__ == "__main__":
    sys.exit(main())
