import logging
import zlib
from pathlib import Path

import numpy as np

from collector import ag as agmod
from collector import arsiv, hiz, ilce
from collector.karo import KAPALI, YOK

log = logging.getLogger("toplayici")
KOL = "trafik_pano"
AG_SURUM = "ag-v1"
YOK_KOD = 255
KAPALI_KOD = 254


def kenar_hizlari(g: np.ndarray, eslesme: np.ndarray, n_kenar: int) -> np.ndarray:
    m = min(len(g), len(eslesme))
    g, e = g[:m], eslesme[:m]
    ort = hiz._kenar_ortalama(g, e, n_kenar)
    kod = np.where(np.isnan(ort), YOK_KOD, np.clip(np.round(ort), 0, 250)).astype(np.uint8)
    kapali = np.bincount(e[(e >= 0) & (g == KAPALI)], minlength=n_kenar) > 0
    kod[kapali & np.isnan(ort)] = KAPALI_KOD
    return kod


def kenar_serbest(a: agmod.Ag, eslesme: np.ndarray, serbest: np.ndarray | None) -> np.ndarray:
    n = len(a.kenar_u)
    yedek = np.array([a.maxspeed[k] * hiz.SINIF_KATSAYI.get(int(a.sinif[k]), 0.6) for k in range(n)], dtype=np.float64)
    if serbest is None:
        return np.clip(np.round(yedek), 5, 250).astype(np.uint8)
    m = min(len(serbest), len(eslesme))
    s, e = serbest[:m], eslesme[:m]
    ok = (e >= 0) & (s > 0)
    top = np.bincount(e[ok], weights=s[ok], minlength=n)
    adet = np.bincount(e[ok], minlength=n)
    sonuc = np.where(adet > 0, top / np.maximum(adet, 1), yedek)
    return np.clip(np.round(sonuc), 5, 250).astype(np.uint8)


def ozet(kod: np.ndarray, serbest: np.ndarray, uzunluk: np.ndarray, orta_e: np.ndarray, orta_b: np.ndarray) -> dict:
    gecerli = kod < KAPALI_KOD
    oran = np.minimum(1.0, kod[gecerli] / np.maximum(serbest[gecerli], 1))
    w = uzunluk[gecerli]
    if not w.sum():
        return {"akis": None, "yogun_pay": None, "ilceler": {}}
    sonuc = {"akis": round(float((oran * w).sum() / w.sum()) * 100, 1),
             "yogun_pay": round(float(w[oran < 0.5].sum() / w.sum()) * 100, 1), "ilceler": {}}
    e, b = orta_e[gecerli], orta_b[gecerli]
    for ad, (g1, k1, b1, d1) in ilce.ILCELER.items():
        m = (e >= g1) & (e < k1) & (b >= b1) & (b < d1)
        if w[m].sum() > 0:
            sonuc["ilceler"][ad] = {"akis": round(float((oran[m] * w[m]).sum() / w[m].sum()) * 100, 1),
                                    "hiz": round(float((kod[gecerli][m] * w[m]).sum() / w[m].sum()), 1)}
    return sonuc


class Pano:
    def __init__(self, klasor: Path, yukleyici, repo: str | None = None):
        self.klasor, self.y, self.repo = Path(klasor), yukleyici, repo
        self.a: agmod.Ag | None = None
        self.eslesme = np.zeros(0, dtype=np.int32)
        self.serbest_kenar: np.ndarray | None = None
        self.serbest_yazildi = False

    def _ag(self) -> agmod.Ag:
        if self.a is None:
            yol = self.klasor / "ag.npz"
            if not yol.exists() and not arsiv.indir(AG_SURUM, "ag.npz", self.klasor, self.repo):
                raise RuntimeError("ag-v1 bulunamadı")
            self.a = agmod.yukle(yol)
            n = len(self.a.kenar_u)
            sinir = np.searchsorted(self.a.nokta_kenar, np.arange(n + 1))
            orta = np.minimum(sinir[:-1] + (sinir[1:] - sinir[:-1]) // 2, len(self.a.nokta_kenar) - 1)
            self.orta_e, self.orta_b = self.a.nokta_enlem[orta], self.a.nokta_boylam[orta]
        return self.a

    def _hazirla(self, enlem: list, boylam: list) -> None:
        a = self._ag()
        if len(self.eslesme) != len(enlem):
            self.eslesme = hiz.eslestir(a, np.array(enlem), np.array(boylam))
            serbest = None
            yol = self.klasor / "serbest.npz"
            if yol.exists():
                with np.load(yol) as d:
                    serbest = d["serbest"].astype(np.float64)
            self.serbest_kenar = kenar_serbest(a, self.eslesme, serbest)
            self.serbest_kaynak = "gece serbest akış" if serbest is not None else "OSM hız sınırı tahmini"
            self.serbest_yazildi = False

    def tur(self, g: np.ndarray, enlem: list, boylam: list, tarih: str, hhmm: str) -> None:
        self._hazirla(enlem, boylam)
        a = self.a
        n = len(a.kenar_u)
        if not self.serbest_yazildi:
            self.y.belge_yaz(KOL, "serbest", {"ag": AG_SURUM, "kenar": n, "tarih": tarih, "kaynak": self.serbest_kaynak,
                                              "serbest": zlib.compress(self.serbest_kenar.tobytes(), 9)})
            self.serbest_yazildi = True
        kod = kenar_hizlari(np.asarray(g), self.eslesme, n)
        oz = ozet(kod, self.serbest_kenar, a.uzunluk.astype(np.float64), self.orta_e, self.orta_b)
        saat = f"{hhmm[:2]}:{hhmm[2:]}"
        self.y.belge_yaz(KOL, f"t_{hhmm}", {"ag": AG_SURUM, "kenar": n, "tarih": tarih, "saat": saat,
                                             "hiz": zlib.compress(kod.tobytes(), 9), **oz})
        self.y.belge_birlestir(KOL, "durum", {"son": hhmm, "son_tarih": tarih,
                                              "turlar": {hhmm: {"tarih": tarih, "akis": oz["akis"], "yogun": oz["yogun_pay"]}}})
        log.info(f"Pano {saat}: akış %{oz['akis']}, {int((kod < KAPALI_KOD).sum())} kenarda hız")


def seri_ekle(y, anahtar: str, tarih: str, yeni: dict[str, dict], adlar: dict[str, str] | None = None, sinir: int = 200) -> None:
    belge = y.belge_oku(KOL, anahtar) or {}
    if belge.get("tarih") != tarih:
        belge = {"tarih": tarih, "seriler": {}, "adlar": {}}
    for k, nokta in yeni.items():
        seri = [p for p in belge["seriler"].get(k, []) if p.get("t") != nokta["t"]]
        seri.append(nokta)
        belge["seriler"][k] = sorted(seri, key=lambda p: p["t"])[-sinir:]
    if adlar:
        belge.setdefault("adlar", {}).update(adlar)
    y.belge_yaz(KOL, anahtar, belge)


def rota_noktalari(kayitlar: list[dict]) -> dict[str, dict]:
    sonuc = {}
    for k in kayitlar:
        if k.get("alternatif", 0) or not k.get("su_an_sn"):
            continue
        sonuc[k["rota"]] = {"t": k["ts"][11:16], "s": round(k["su_an_sn"] / 60, 1), "n": round(k.get("normal_sn", 0) / 60, 1),
                            "f": round(k.get("trafiksiz_sn", 0) / 60, 1), "km": round(k.get("mesafe_m", 0) / 1000, 1)}
    return sonuc


def hat_noktalari(kayitlar: list[dict]) -> tuple[dict[str, dict], dict[str, str]]:
    sonuc, adlar = {}, {}
    for k in kayitlar:
        o = k.get("otobus") or {}
        if not o.get("su_an_sn"):
            continue
        sonuc[k["id"]] = {"t": str(k.get("ts", ""))[11:16], "s": round(o["su_an_sn"] / 60, 1),
                          "n": round(o.get("normal_sn", 0) / 60, 1), "f": round(o.get("trafiksiz_sn", 0) / 60, 1)}
        adlar[k["id"]] = k.get("ad", "")
    return sonuc, adlar


class DonmusSuzgec:
    def __init__(self, esik_sn: int = 15 * 60):
        self.esik = esik_sn
        self.gorulen: dict = {}

    def hareketli_mi(self, otobus_id, enlem: float, boylam: float, t: float) -> bool:
        konum = (round(enlem, 4), round(boylam, 4))
        eski = self.gorulen.get(otobus_id)
        if not eski or eski[0] != konum:
            self.gorulen[otobus_id] = (konum, t)
            return True
        return t - eski[1] < self.esik


def otobus_belgesi(tur: dict, ts: str, suzgec: DonmusSuzgec | None = None) -> dict:
    sonuc = []
    for hat, h in tur.get("hatlar", {}).items():
        for o in h["o"]:
            if suzgec is None or suzgec.hareketli_mi(o[0], o[1], o[2], h["t"]):
                sonuc.append({"h": hat, "e": o[1], "b": o[2]})
    return {"ts": ts, "otobusler": sonuc}
