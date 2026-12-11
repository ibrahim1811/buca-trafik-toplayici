import argparse
import json
import logging
import sys
import time
from pathlib import Path

import requests

from collector import ag, arsiv
from collector import config as C

log = logging.getLogger("toplayici")
SUNUCULAR = ("https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter")
SORGU = ('[out:json][timeout:300];way["highway"~"^(' + "|".join(ag.SINIF) + ')$"]({g},{b},{k},{d});(._;>;);out body qt;')
KLASOR = C.KOK / "data" / "ag"
PARCA = 8


def parca_indir(i: int, j: int, bbox: tuple) -> Path:
    yol = KLASOR / f"parca_{i}_{j}.json"
    if yol.exists():
        return yol
    g0, k0, b0, d0 = bbox
    dg, db = (k0 - g0) / PARCA, (d0 - b0) / PARCA
    sorgu = SORGU.format(g=g0 + i * dg, k=g0 + (i + 1) * dg, b=b0 + j * db, d=b0 + (j + 1) * db)
    bekle = 15
    for deneme in range(12):
        url = SUNUCULAR[deneme % len(SUNUCULAR)]
        try:
            r = requests.post(url, data={"data": sorgu}, headers={"User-Agent": "trafik-toplayici/1.0"}, timeout=400)
            if r.status_code == 200 and r.content.startswith(b"{"):
                yol.write_bytes(r.content)
                log.info(f"parça {i},{j}: {len(r.content) // 1024} KB ({url})")
                return yol
            log.warning(f"parça {i},{j}: {r.status_code} {url} {r.content[:120]!r}")
        except requests.RequestException as e:
            log.warning(f"parça {i},{j}: {e}")
        time.sleep(bekle)
        bekle = min(bekle * 2, 600)
    raise RuntimeError(f"parça {i},{j} indirilemedi")


def pbf_oku(yol: Path, bbox: tuple) -> list[dict]:
    import osmium
    g, k, b, d = bbox
    dugumler: dict[int, tuple[float, float]] = {}
    yollar: list[dict] = []

    class Isleyici(osmium.SimpleHandler):
        def way(self, w):
            hw = w.tags.get("highway")
            if hw not in ag.SINIF:
                return
            noktalar = []
            for n in w.nodes:
                if n.location.valid():
                    noktalar.append((n.ref, n.location.lat, n.location.lon))
            if not any(g <= la <= k and b <= lo <= d for _, la, lo in noktalar):
                return
            for ref, la, lo in noktalar:
                dugumler[ref] = (la, lo)
            yollar.append({"type": "way", "id": w.id, "nodes": [r for r, _, _ in noktalar], "tags": dict(w.tags)})

    Isleyici().apply_file(str(yol), locations=True, idx="flex_mem")
    return [{"type": "node", "id": i, "lat": la, "lon": lo} for i, (la, lo) in dugumler.items()] + yollar


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--yukle", action="store_true", help="ag.npz'yi ag-v1 release'ine yükle")
    p.add_argument("--pbf", help="Overpass yerine yerel .osm.pbf dosyası (ör. Geofabrik turkey-latest)")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    KLASOR.mkdir(parents=True, exist_ok=True)
    from collector.karo import BBOX
    ogeler, gorulen = [], set()
    if args.pbf:
        ogeler = pbf_oku(Path(args.pbf), BBOX)
        gorulen = None
    for i in range(PARCA if gorulen is not None else 0):
        for j in range(PARCA):
            for o in json.loads(parca_indir(i, j, BBOX).read_text(encoding="utf-8"))["elements"]:
                if (o["type"], o["id"]) not in gorulen:
                    gorulen.add((o["type"], o["id"]))
                    ogeler.append(o)
    a = ag.kur(ogeler)
    ag.kaydet(a, KLASOR / "ag.npz")
    log.info(f"Ağ: {len(a.dugum_enlem)} düğüm, {len(a.kenar_u)} kenar, {(KLASOR / 'ag.npz').stat().st_size // 1024} KB")
    if args.yukle:
        arsiv.yukle("ag-v1", [KLASOR / "ag.npz"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
