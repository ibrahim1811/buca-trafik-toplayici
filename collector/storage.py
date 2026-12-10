import json
import os
import statistics
import threading
from pathlib import Path

from . import config as C
from . import hesap

_kilit = threading.Lock()


def _gun_klasoru(gun: str) -> Path:
    p = C.RAW / gun
    p.mkdir(parents=True, exist_ok=True)
    return p


def satir_ekle(dosya: str, kayit: dict) -> None:
    gun = kayit["ts"][:10]
    yol = _gun_klasoru(gun) / dosya
    satir = json.dumps(kayit, ensure_ascii=False, separators=(",", ":"))
    with _kilit:
        with open(yol, "a", encoding="utf-8") as f:
            f.write(satir + "\n")
            f.flush()
            os.fsync(f.fileno())


def json_yaz(yol: Path, veri) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_suffix(yol.suffix + ".tmp")
    gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(gecici, yol)


def geometri_var_mi(rota_id: str, gun: str) -> bool:
    return (C.GEOMETRI / f"{rota_id}_{gun}.json").exists()


def geometri_kaydet(rota_id: str, gun: str, noktalar: list) -> None:
    json_yaz(C.GEOMETRI / f"{rota_id}_{gun}.json", {
        "sema_surumu": C.SEMA_SURUMU, "rota": rota_id, "tarih": gun, "noktalar": noktalar,
    })


def _oku(gun: str, dosya: str):
    yol = C.RAW / gun / dosya
    if not yol.exists():
        return
    with open(yol, encoding="utf-8") as f:
        for satir in f:
            satir = satir.strip()
            if not satir:
                continue
            try:
                yield json.loads(satir)
            except json.JSONDecodeError:
                continue


def gunluk_ozet(gun: str, cfg: dict) -> dict:
    esikler = cfg["esikler"]
    rotalar: dict = {}
    for k in _oku(gun, "tomtom.jsonl"):
        if "hata" in k or "su_an_sn" not in k:
            continue
        r = rotalar.setdefault(k["rota"], {"mesafe_m": None, "slotlar": []})
        r["mesafe_m"] = k.get("mesafe_m") or r["mesafe_m"]
        oran = k.get("oran")
        r["slotlar"].append({
            "saat": k["ts"][11:16],
            "su_an_dk": hesap.dakika(k["su_an_sn"]),
            "normal_dk": hesap.dakika(k.get("normal_sn")),
            "trafiksiz_dk": hesap.dakika(k.get("trafiksiz_sn")),
            "gecikme_dk": hesap.dakika(k.get("gecikme_sn")),
            "oran": oran,
            "seviye": hesap.seviye(oran, esikler),
        })
    for r in rotalar.values():
        s = r["slotlar"]
        s.sort(key=lambda x: x["saat"])
        en_yogun = max(s, key=lambda x: x["su_an_dk"])
        en_akici = min(s, key=lambda x: x["su_an_dk"])
        r["en_yogun"] = {"saat": en_yogun["saat"], "su_an_dk": en_yogun["su_an_dk"]}
        r["en_akici"] = {"saat": en_akici["saat"], "su_an_dk": en_akici["su_an_dk"]}

    hatlar: dict = {}
    for k in _oku(gun, "eshot_konum.jsonl"):
        h = hatlar.setdefault(k["hat"], {"sorgu": 0, "hatali_sorgu": 0, "aktifler": []})
        if "hata" in k:
            h["hatali_sorgu"] += 1
            continue
        h["sorgu"] += 1
        h["aktifler"].append(len(k.get("otobusler", [])))
    hat_ozet = {
        hat: {
            "gozlem_sayisi": sum(h["aktifler"]),
            "basarili_sorgu": h["sorgu"],
            "hatali_sorgu": h["hatali_sorgu"],
            "ortalama_aktif_otobus": round(statistics.mean(h["aktifler"]), 2) if h["aktifler"] else 0,
        }
        for hat, h in hatlar.items()
    }

    return {
        "sema_surumu": C.SEMA_SURUMU,
        "tarih": gun,
        "olusturma": C.iso(C.simdi(cfg)),
        "esikler": esikler,
        "rotalar": rotalar,
        "hatlar": hat_ozet,
    }


def disa_aktar(gun: str | None, cfg: dict) -> Path:
    gun = gun or C.simdi(cfg).date().isoformat()
    yol = C.EXPORT / f"ozet_{gun}.json"
    json_yaz(yol, gunluk_ozet(gun, cfg))
    return yol


def firestore_yukle(yol: Path) -> None:
    raise NotImplementedError("Aşama 2")
