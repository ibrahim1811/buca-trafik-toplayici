import json
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import requests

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
        hiz = KAPALI if p.get("road_closure") else max(0, min(253, round(float(p.get("traffic_level") or 0))))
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
                    if anahtar not in sonuc:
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
        Path(yol).write_text(json.dumps({"anahtarlar": self.anahtarlar, "enlem": self.enlem,
                                         "boylam": self.boylam, "tip": self.tip}), encoding="utf-8")

    @classmethod
    def yukle(cls, yol: Path) -> "HucreKaydi":
        k = cls()
        if Path(yol).exists():
            d = json.loads(Path(yol).read_text(encoding="utf-8"))
            k.anahtarlar, k.enlem, k.boylam, k.tip = d["anahtarlar"], d["enlem"], d["boylam"], d["tip"]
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
        return xy, (r.content if r.status_code == 200 and r.content else None)

    with ThreadPoolExecutor(paralel) as havuz:
        return dict(havuz.map(tek, xy_listesi))
