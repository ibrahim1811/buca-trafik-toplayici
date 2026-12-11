import json
import threading
import logging
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import requests

from collector import arsiv

log = logging.getLogger(__name__)

URL = "https://api.tomtom.com/traffic/map/4/tile/flow/absolute/{z}/{x}/{y}.pbf"
Z = 13
BBOX = (38.05, 38.75, 26.70, 27.55)
EXTENT = 4096
HUCRE_PX = 32
YOK = 255
KAPALI = 254


def _xy(enlem: float, boylam: float, z: int) -> tuple[int, int]:
    n = 2 ** z
    x = int((boylam + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(enlem))) / math.pi) / 2 * n)
    return x, y


def karolar(bbox: tuple = BBOX, z: int = Z) -> list[tuple[int, int]]:
    g, k, b, d = bbox
    x0, y0 = _xy(k, b, z)
    x1, y1 = _xy(g, d, z)
    return [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def _enlem_boylam(x: int, y: int, px: float, py_asagi: float, z: int) -> tuple[float, float]:
    n = 2 ** z
    gx, gy = x + px / EXTENT, y + py_asagi / EXTENT
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * gy / n)))), gx / n * 360 - 180


def _cizgiler(geom: dict) -> list:
    if geom["type"] == "LineString":
        return [geom["coordinates"]]
    if geom["type"] == "MultiLineString":
        return geom["coordinates"]
    return []


def ornekle(pbf: bytes | None, x: int, y: int, z: int = Z) -> list[tuple]:
    if not pbf:
        return []
    import mapbox_vector_tile
    katman = mapbox_vector_tile.decode(pbf).get("Traffic flow") or {}
    extent = katman.get("extent", EXTENT)
    sonuc = {}
    for f in katman.get("features", []):
        p = f.get("properties", {})
        seviye = p.get("traffic_level")
        if p.get("road_closure"):
            hiz = KAPALI
        elif seviye is None:
            hiz = YOK
        else:
            hiz = max(0, min(253, round(float(seviye))))
        tip = p.get("road_type", "")
        for cizgi in _cizgiler(f["geometry"]):
            for (ax, ay), (bx, by) in zip(cizgi, cizgi[1:] or cizgi):
                uzunluk = math.hypot(bx - ax, by - ay)
                adim = max(1, math.ceil(uzunluk / HUCRE_PX))
                for i in range(adim + 1):
                    px = (ax + (bx - ax) * i / adim) * EXTENT / extent
                    py = EXTENT - (ay + (by - ay) * i / adim) * EXTENT / extent
                    if not (0 <= px < EXTENT and 0 <= py < EXTENT):
                        continue
                    anahtar = f"{x}:{y}:{int(px // HUCRE_PX)}:{int(py // HUCRE_PX)}"
                    if anahtar not in sonuc or (sonuc[anahtar][1] == YOK and hiz != YOK):
                        cx = (int(px // HUCRE_PX) + 0.5) * HUCRE_PX
                        cy = (int(py // HUCRE_PX) + 0.5) * HUCRE_PX
                        enlem, boylam = _enlem_boylam(x, y, cx, cy, z)
                        sonuc[anahtar] = (anahtar, hiz, tip, round(enlem, 6), round(boylam, 6))
    return list(sonuc.values())


class HucreKaydi:
    def __init__(self):
        self.indeks: dict[str, int] = {}
        self.anahtarlar: list[str] = []
        self.enlem: list[float] = []
        self.boylam: list[float] = []
        self.tip: list[str] = []

    def __len__(self) -> int:
        return len(self.anahtarlar)

    def ekle_veya_bul(self, anahtar: str, enlem: float, boylam: float, tip: str) -> int:
        i = self.indeks.get(anahtar)
        if i is None:
            i = self.indeks[anahtar] = len(self.anahtarlar)
            self.anahtarlar.append(anahtar)
            self.enlem.append(enlem)
            self.boylam.append(boylam)
            self.tip.append(tip)
        return i

    def kaydet(self, yol: Path) -> None:
        tipler = sorted(set(self.tip))
        kod = {t: i for i, t in enumerate(tipler)}
        xy = np.array([[int(p) for p in a.split(":")] for a in self.anahtarlar], dtype=np.int32).reshape(-1, 4)
        with open(yol, "wb") as f:
            np.savez_compressed(f, xy=xy, enlem=np.array(self.enlem, dtype=np.float64),
                                boylam=np.array(self.boylam, dtype=np.float64),
                                tip=np.array([kod[t] for t in self.tip], dtype=np.uint8), tipler=np.array(tipler, dtype=str))

    @classmethod
    def yukle_klasor(cls, klasor: Path) -> "HucreKaydi":
        adaylar = []
        for ad in ("hucreler.npz", "hucreler_yedek.npz"):
            try:
                adaylar.append(cls.yukle(Path(klasor) / ad))
            except Exception as e:
                log.warning(f"{ad} okunamadı: {e}")
        return max(adaylar, key=len) if adaylar else cls()

    @classmethod
    def yukle(cls, yol: Path) -> "HucreKaydi":
        k = cls()
        if Path(yol).exists():
            d = np.load(yol)
            tipler = [str(t) for t in d["tipler"]]
            k.anahtarlar = [":".join(str(v) for v in r) for r in d["xy"].tolist()]
            k.enlem, k.boylam = d["enlem"].tolist(), d["boylam"].tolist()
            k.tip = [tipler[i] for i in d["tip"].tolist()]
            k.indeks = {a: i for i, a in enumerate(k.anahtarlar)}
        return k


def goruntu(ornekler: list[tuple], kayit: HucreKaydi) -> np.ndarray:
    idx = [kayit.ekle_veya_bul(a, e, b, t) for a, _, t, e, b in ornekler]
    g = np.full(len(kayit), YOK, dtype=np.uint8)
    for i, (_, hiz, *_r) in zip(idx, ornekler):
        g[i] = hiz
    return g


def indir(xy_listesi: list[tuple[int, int]], sayac_fn, anahtar: str, paralel: int = 8, z: int = Z) -> dict:
    def tek(xy):
        if not sayac_fn():
            return xy, None
        try:
            r = requests.get(URL.format(z=z, x=xy[0], y=xy[1]), params={"key": anahtar}, timeout=15)
        except requests.RequestException:
            return xy, None
        return xy, (r.content if r.status_code == 200 else None)

    with ThreadPoolExecutor(paralel) as havuz:
        return dict(havuz.map(tek, xy_listesi))


class KaroOturumu:
    def __init__(self, klasor: Path, depo, limit: int = 45000, repo: str | None = None):
        self.klasor, self.depo, self.limit, self.repo = Path(klasor), depo, limit, repo
        self.kayit = HucreKaydi()
        self.bos: set = set()
        self.goruntuler: dict[str, np.ndarray] = {}
        self.acik = False
        self.gun = ""
        self.kilit = threading.Lock()
        self.tur_sonrasi = None

    def baslat(self, gun: str) -> bool:
        self.gun = gun
        self.klasor.mkdir(parents=True, exist_ok=True)
        try:
            arsiv.indir("karo-hucreler", "*", self.klasor, self.repo)
        except arsiv.ArsivHatasi as e:
            log.warning(f"Karo hücre kaydı indirilemedi, karo kapalı: {e}")
            return False
        self.kayit = HucreKaydi.yukle_klasor(self.klasor)
        bos = self.klasor / "bos.json"
        if not len(self.kayit) and (bos.exists() or (self.klasor / "serbest.npz").exists()):
            log.error("Release'te hücre kaydı yok ama diğer dosyalar var; indeks kaymasını önlemek için karo kapalı")
            return False
        self.bos = {tuple(x) for x in json.loads(bos.read_text(encoding="utf-8"))} if bos.exists() else set()
        self.acik = True
        return True

    def _kullanilan(self) -> int:
        try:
            return int(self.depo.karo_oku(self.gun))
        except Exception as e:
            log.warning(f"Karo sayacı okunamadı: {e}")
            return self.limit

    def tur(self, hhmm: str, anahtar: str) -> int:
        if not self.acik:
            return 0
        hedef = [xy for xy in karolar() if xy not in self.bos]
        if self._kullanilan() + len(hedef) > self.limit:
            log.warning("Karo günlük sınırı doldu, tur atlandı")
            return 0
        veri = indir(hedef, lambda: True, anahtar=anahtar)
        try:
            self.depo.karo_artir(self.gun, len(hedef))
        except Exception as e:
            log.warning(f"Karo sayacı yazılamadı: {e}")
        ornekler = []
        for (x, y), pbf in veri.items():
            try:
                o = ornekle(pbf, x, y) if pbf else []
            except Exception as e:
                log.warning(f"Karo {x},{y} çözülemedi: {e}")
                continue
            if pbf is not None and not o:
                self.bos.add((x, y))
            ornekler.extend(o)
        with self.kilit:
            g = self.goruntuler[hhmm] = goruntu(ornekler, self.kayit)
            enlem, boylam = list(self.kayit.enlem), list(self.kayit.boylam)
        hatali = sum(1 for v in veri.values() if v is None)
        log.info(f"Karo turu {hhmm}: {len(hedef)} karo, {hatali} hatalı, {len(ornekler)} hücre")
        if self.tur_sonrasi:
            try:
                self.tur_sonrasi(g, enlem, boylam, self.gun, hhmm)
            except Exception as e:
                log.warning(f"Karo tur sonrası işlem başarısız: {e}")
        return len(hedef)

    def bitir(self, tarih: str) -> None:
        with self.kilit:
            if not self.acik or not self.goruntuler:
                return
            try:
                self._yukle(tarih)
            except Exception as e:
                log.warning(f"Karo arşivi yüklenemedi: {e}")

    def _yukle(self, tarih: str) -> None:
        self.kayit.kaydet(self.klasor / "hucreler.npz")
        self.kayit.kaydet(self.klasor / "hucreler_yedek.npz")
        (self.klasor / "bos.json").write_text(json.dumps(sorted(self.bos)), encoding="utf-8")
        arsiv.yukle("karo-hucreler", [self.klasor / "hucreler.npz", self.klasor / "bos.json"], self.repo)
        dosya = self.klasor / f"{min(self.goruntuler)}.npz"
        with open(dosya, "wb") as f:
            np.savez_compressed(f, **{f"t{k}": v for k, v in self.goruntuler.items()})
        arsiv.yukle(f"karo-{tarih}", [dosya], self.repo)
        try:
            arsiv.yukle("karo-hucreler", [self.klasor / "hucreler_yedek.npz"], self.repo)
        except arsiv.ArsivHatasi as e:
            log.warning(f"Yedek hücre kaydı yüklenemedi: {e}")
