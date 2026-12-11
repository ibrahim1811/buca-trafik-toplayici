import argparse
import base64
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

import eshot_genel
from collector import ag, arsiv, hiz, ilce
from collector import config as C
from collector.karo import KAPALI, HucreKaydi
from karo_gece import gunu_yukle, serbest_oku

KLASOR = C.KOK / "data" / "pano"
IZMIR = ZoneInfo("Europe/Istanbul")
OLCEK = 1e5
TOLERANS_M = 4.0
ARKA_SINIF = 6


def _rdp(x: np.ndarray, y: np.ndarray, tol: float) -> np.ndarray:
    tut = np.zeros(len(x), dtype=bool)
    tut[0] = tut[-1] = True
    yigin = [(0, len(x) - 1)]
    while yigin:
        i, j = yigin.pop()
        if j <= i + 1:
            continue
        dx, dy = x[j] - x[i], y[j] - y[i]
        n = np.hypot(dx, dy) or 1e-9
        d = np.abs(dy * (x[i + 1:j] - x[i]) - dx * (y[i + 1:j] - y[i])) / n
        k = int(np.argmax(d))
        if d[k] > tol:
            tut[i + 1 + k] = True
            yigin += [(i, i + 1 + k), (i + 1 + k, j)]
    return tut


def _kodla(enlem: np.ndarray, boylam: np.ndarray) -> list[int]:
    e = np.round(enlem * OLCEK).astype(np.int64)
    b = np.round(boylam * OLCEK).astype(np.int64)
    de, db = np.diff(e, prepend=0), np.diff(b, prepend=0)
    return np.column_stack([de, db]).ravel().tolist()


def _sadelestir(enlem: np.ndarray, boylam: np.ndarray, tol: float) -> tuple[np.ndarray, np.ndarray]:
    x, y = boylam * ag.BOYLAM_M, enlem * ag.ENLEM_M
    m = _rdp(x, y, tol)
    return enlem[m], boylam[m]


def yol_geometrisi(a: ag.Ag, secili: np.ndarray) -> dict:
    sinir = np.searchsorted(a.nokta_kenar, np.arange(len(a.kenar_u) + 1))
    geo, sinif, ad = [], [], []
    for k in secili:
        s, b = sinir[k], sinir[k + 1]
        if b - s < 2:
            geo.append([]); sinif.append(int(a.sinif[k])); ad.append(-1)
            continue
        e, bo = _sadelestir(a.nokta_enlem[s:b], a.nokta_boylam[s:b], TOLERANS_M)
        geo.append(_kodla(e, bo))
        sinif.append(int(a.sinif[k]))
        ad.append(int(a.ad[k]))
    return {"g": geo, "s": sinif, "a": ad}


def _b64(dizi: np.ndarray) -> str:
    return base64.b64encode(dizi.astype(np.uint8).tobytes()).decode()


def kiyi(kaynak: Path) -> list:
    if not kaynak.exists():
        return []
    veri = json.loads(kaynak.read_text(encoding="utf-8"))
    sonuc = []
    for el in veri.get("elements", []):
        g = el.get("geometry") or []
        if len(g) < 2:
            continue
        e = np.array([p["lat"] for p in g]); b = np.array([p["lon"] for p in g])
        e, b = _sadelestir(e, b, 12.0)
        sonuc.append(_kodla(e, b))
    return sonuc


def firestore_oku(tarih: str) -> tuple[list, list]:
    try:
        from collector.firestore import baglan
        g = baglan().collection("trafik_gunler").document(tarih)
        tomtom = [d.to_dict() for d in g.collection("tomtom").stream()]
        hatlar = [d.to_dict() for d in g.collection("hat_sure").stream()]
    except Exception as e:
        print(f"Firestore okunamadı: {e}")
        return [], []
    rotalar = []
    for t in tomtom:
        if t.get("alternatif", 0) or not t.get("su_an_sn"):
            continue
        rotalar.append({"rota": t["rota"], "ts": t["ts"][11:16], "su_an": round(t["su_an_sn"] / 60, 1),
                        "normal": round(t.get("normal_sn", 0) / 60, 1), "trafiksiz": round(t.get("trafiksiz_sn", 0) / 60, 1),
                        "km": round(t.get("mesafe_m", 0) / 1000, 1)})
    otobus = []
    for h in hatlar:
        o = h.get("otobus") or {}
        if not o.get("su_an_sn"):
            continue
        otobus.append({"hat": h["id"], "ad": h.get("ad", ""), "ts": str(h.get("ts", ""))[11:16],
                       "su_an": round(o["su_an_sn"] / 60, 1), "normal": round(o.get("normal_sn", 0) / 60, 1),
                       "trafiksiz": round(o.get("trafiksiz_sn", 0) / 60, 1)})
    rotalar.sort(key=lambda r: (r["rota"], r["ts"]))
    otobus.sort(key=lambda r: (r["hat"], r["ts"]))
    return rotalar, otobus


def uret(tarih: str, cikti: Path, kiyi_dosya: Path) -> dict:
    KLASOR.mkdir(parents=True, exist_ok=True)
    cikti.mkdir(parents=True, exist_ok=True)
    arsiv.indir("karo-hucreler", "hucreler*.npz", KLASOR)
    kayit = HucreKaydi.yukle_klasor(KLASOR)
    enlem, boylam = np.array(kayit.enlem), np.array(kayit.boylam)
    n = len(enlem)
    goruntuler = {k: ilce.doldur(v, n) for k, v in gunu_yukle(KLASOR, tarih).items()}
    if not goruntuler:
        raise SystemExit(f"{tarih} için karo görüntüsü yok")
    serbest_kaynak = "bugünkü ölçümlerin en hızlı %10'u (geçici)"
    s_eski = None
    if arsiv.indir("karo-hucreler", "serbest.npz", KLASOR):
        s_eski, s_tarih = serbest_oku(KLASOR / "serbest.npz")
        if s_eski is not None and (s_eski > 0).sum() > n * 0.3:
            serbest_kaynak = f"gece hesaplanan serbest akış ({s_tarih})"
        else:
            s_eski = None
    serbest = ilce.serbest_guncelle(s_eski, [] if s_eski is not None else list(goruntuler.values()), n)
    turlar = sorted(goruntuler)

    if not (KLASOR / "ag.npz").exists():
        arsiv.indir("ag-v1", "ag.npz", KLASOR)
    a = ag.yukle(KLASOR / "ag.npz")
    nk = len(a.kenar_u)
    eslesme = hiz.eslestir(a, enlem, boylam)
    hizlar = np.stack([hiz._kenar_ortalama(goruntuler[t], eslesme, nk) for t in turlar])
    s_ok = (eslesme >= 0) & (serbest > 0)
    toplam = np.bincount(eslesme[s_ok], weights=serbest[s_ok], minlength=nk)
    adet = np.bincount(eslesme[s_ok], minlength=nk)
    k_serbest = np.where(adet > 0, toplam / np.maximum(adet, 1), np.nan)
    kapali = np.stack([np.bincount(eslesme[(eslesme >= 0) & (goruntuler[t] == KAPALI)], minlength=nk) > 0 for t in turlar])

    veri_var = ~np.all(np.isnan(hizlar), axis=0) & ~np.isnan(k_serbest)
    secili = np.flatnonzero(veri_var | (a.sinif <= ARKA_SINIF))
    yol = yol_geometrisi(a, secili)
    adlar_kull = sorted({x for x in yol["a"] if x >= 0})
    yeni = {x: i for i, x in enumerate(adlar_kull)}
    yol["a"] = [yeni.get(x, -1) for x in yol["a"]]
    yol["n"] = [a.adlar[x] for x in adlar_kull]

    h = hizlar[:, secili]
    kod = np.where(np.isnan(h), 255, np.clip(np.round(h), 0, 250)).astype(np.uint8)
    kod[kapali[:, secili]] = 254
    sb = np.where(np.isnan(k_serbest[secili]), 255, np.clip(np.round(k_serbest[secili]), 1, 250)).astype(np.uint8)
    trafik = {"turlar": [f"{t[:2]}:{t[2:]}" for t in turlar], "hiz": [_b64(r) for r in kod], "serbest": _b64(sb)}

    sehir, ilceler = [], []
    for t in turlar:
        g = goruntuler[t].astype(np.float32)
        m = (g < KAPALI) & (serbest > 0)
        o = np.minimum(1.0, g[m] / serbest[m])
        sehir.append({"saat": f"{t[:2]}:{t[2:]}", "akis": round(float(o.mean()) * 100, 1), "yogun_pay": round(float((o < 0.5).mean()) * 100, 1)})
    for ad_, saatler in ilce.ozet(goruntuler, serbest, enlem, boylam).items():
        for s, d in saatler.items():
            ilceler.append({"ilce": ad_, "saat": s, "akis": round(d["oran"] * 100, 1), "hiz": d["hiz"]})

    otobus = []
    try:
        etur = eshot_genel.gunu_yukle(KLASOR / "eshot", tarih)
    except arsiv.ArsivHatasi:
        etur = []
    sonlar: dict = {}
    for tur in etur:
        for hat, hh in tur.get("hatlar", {}).items():
            if hat not in sonlar or hh["t"] >= sonlar[hat]["t"]:
                sonlar[hat] = hh
    for hat, hh in sonlar.items():
        for o in hh["o"]:
            otobus.append({"hat": hat, "enlem": o[1], "boylam": o[2], "saat": datetime.fromtimestamp(hh["t"], IZMIR).strftime("%H:%M")})

    rotalar, hat_sure = firestore_oku(tarih)
    ozet = {"tarih": tarih, "son_tur": trafik["turlar"][-1], "tur_sayisi": len(turlar), "hucre": n, "kenar": len(secili),
            "serbest_kaynak": serbest_kaynak, "uretildi": datetime.now(IZMIR).isoformat(timespec="minutes")}
    dosyalar = {"yol": yol, "trafik": trafik, "kiyi": kiyi(kiyi_dosya), "sehir": sehir, "ilceler": ilceler,
                "otobus": otobus, "rotalar": rotalar, "hat_sure": hat_sure, "ozet": ozet}
    for ad_, v in dosyalar.items():
        (cikti / f"{ad_}.json").write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return ozet


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--tarih", default=datetime.now(IZMIR).strftime("%Y-%m-%d"))
    p.add_argument("--cikti", default=str(KLASOR / "site" / "veri"))
    p.add_argument("--kiyi", default=str(KLASOR / "kiyi.json"))
    ar = p.parse_args()
    print(json.dumps(uret(ar.tarih, Path(ar.cikti), Path(ar.kiyi)), ensure_ascii=False))
