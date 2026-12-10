import json
import os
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


def bos_ozet(gun: str, cfg: dict) -> dict:
    return {
        "sema_surumu": C.SEMA_SURUMU,
        "tarih": gun,
        "olusturma": C.iso(C.simdi(cfg)),
        "esikler": cfg["esikler"],
        "rotalar": {},
        "hatlar": {},
        "hat_sureleri": {},
    }


def ozete_ekle(ozet: dict, tomtom_kayitlari, konum_kayitlari, cfg: dict, hat_kayitlari=()) -> dict:
    """Yerel export ve Firestore aynı hesabı kullanır; aynı slot ikinci kez eklenirse üzerine yazılır."""
    esikler = cfg["esikler"]
    ozet["esikler"] = esikler
    ozet["olusturma"] = C.iso(C.simdi(cfg))
    for k in tomtom_kayitlari:
        if "hata" in k or "su_an_sn" not in k:
            continue
        r = ozet["rotalar"].setdefault(k["rota"], {"mesafe_m": None, "slotlar": []})
        r["mesafe_m"] = k.get("mesafe_m") or r["mesafe_m"]
        oran = k.get("oran")
        slot = {
            "saat": k["ts"][11:16],
            "su_an_dk": hesap.dakika(k["su_an_sn"]),
            "normal_dk": hesap.dakika(k.get("normal_sn")),
            "trafiksiz_dk": hesap.dakika(k.get("trafiksiz_sn")),
            "gecikme_dk": hesap.dakika(k.get("gecikme_sn")),
            "oran": oran,
            "seviye": hesap.seviye(oran, esikler),
        }
        r["slotlar"] = [x for x in r["slotlar"] if x["saat"] != slot["saat"]] + [slot]
    for r in ozet["rotalar"].values():
        s = r["slotlar"]
        s.sort(key=lambda x: x["saat"])
        en_yogun = max(s, key=lambda x: x["su_an_dk"])
        en_akici = min(s, key=lambda x: x["su_an_dk"])
        r["en_yogun"] = {"saat": en_yogun["saat"], "su_an_dk": en_yogun["su_an_dk"]}
        r["en_akici"] = {"saat": en_akici["saat"], "su_an_dk": en_akici["su_an_dk"]}

    for k in konum_kayitlari:
        h = ozet["hatlar"].setdefault(k["hat"], {
            "gozlem_sayisi": 0, "basarili_sorgu": 0, "hatali_sorgu": 0, "ortalama_aktif_otobus": 0,
        })
        if "hata" in k:
            h["hatali_sorgu"] += 1
            continue
        h["basarili_sorgu"] += 1
        h["gozlem_sayisi"] += len(k.get("otobusler", []))
    for h in ozet["hatlar"].values():
        h["ortalama_aktif_otobus"] = round(h["gozlem_sayisi"] / h["basarili_sorgu"], 2) if h["basarili_sorgu"] else 0
    hs = ozet.setdefault("hat_sureleri", {})
    for k in hat_kayitlari:
        if "hata" in k or "otobus" not in k:
            continue
        h = hs.setdefault(k["id"], {"hat": k["hat"], "yon": k["yon"], "ad": k["ad"], "slotlar": []})
        h.update(mesafe_m=k.get("mesafe_m"), durak_sayisi=k.get("durak_sayisi"))
        ev = k.get("ev_duragi")
        if ev:
            h["ev_duragi"] = {"durak_id": ev["durak_id"], "ad": ev["ad"], "yuruyus_m": ev["yuruyus_m"]}
        slot = {
            "saat": k["ts"][11:16],
            "otobus_dk": hesap.dakika(k["otobus"].get("su_an_sn")),
            "otobus_normal_dk": hesap.dakika(k["otobus"].get("normal_sn")),
            "otobus_trafiksiz_dk": hesap.dakika(k["otobus"].get("trafiksiz_sn")),
            "yol_dk": hesap.dakika(k["yol"].get("su_an_sn")),
            "oran": k.get("oran"),
            "seviye": hesap.seviye(k.get("oran"), esikler),
            "ev_kadar_dk": hesap.dakika(ev["kadar_su_an_sn"]) if ev else None,
            "ev_sonra_dk": hesap.dakika(ev["sonra_su_an_sn"]) if ev else None,
        }
        h["slotlar"] = [x for x in h["slotlar"] if x["saat"] != slot["saat"]] + [slot]
    for h in hs.values():
        s = h["slotlar"]
        s.sort(key=lambda x: x["saat"])
        en_yogun = max(s, key=lambda x: x["otobus_dk"])
        en_akici = min(s, key=lambda x: x["otobus_dk"])
        h["en_yogun"] = {"saat": en_yogun["saat"], "otobus_dk": en_yogun["otobus_dk"]}
        h["en_akici"] = {"saat": en_akici["saat"], "otobus_dk": en_akici["otobus_dk"]}
    return ozet


def gunluk_ozet(gun: str, cfg: dict) -> dict:
    return ozete_ekle(bos_ozet(gun, cfg), _oku(gun, "tomtom.jsonl"), _oku(gun, "eshot_konum.jsonl"), cfg, _oku(gun, "tomtom_hat.jsonl"))


def disa_aktar(gun: str | None, cfg: dict) -> Path:
    gun = gun or C.simdi(cfg).date().isoformat()
    yol = C.EXPORT / f"ozet_{gun}.json"
    json_yaz(yol, gunluk_ozet(gun, cfg))
    return yol

