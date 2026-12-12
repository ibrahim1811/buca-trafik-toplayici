import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from collector import otobus

YON = {"0": "gidis", "1": "donus"}


def cikar(klasor: Path) -> dict:
    def oku(ad):
        with open(klasor / f"{ad}.txt", encoding="utf-8-sig", newline="") as f:
            yield from csv.DictReader(f)

    hatlar = {r["route_id"]: r["route_short_name"].strip() for r in oku("routes")}
    seferler = {t["trip_id"]: (hatlar[t["route_id"]], YON[t["direction_id"]])
                for t in oku("trips") if t["route_id"] in hatlar and t["direction_id"] in YON}
    sira = defaultdict(list)
    for s in oku("stop_times"):
        if s["trip_id"] in seferler:
            sira[s["trip_id"]].append((int(s["stop_sequence"]), int(s["stop_id"])))
    desen = defaultdict(Counter)
    for sefer, duraklar in sira.items():
        desen[seferler[sefer]][tuple(d for _, d in sorted(duraklar))] += 1
    sonuc = {}
    for (hat, yon), sayac in sorted(desen.items()):
        sonuc.setdefault(hat, {})[yon] = list(sayac.most_common(1)[0][0])
    return sonuc


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="ESHOT GTFS klasöründen hat/yön durak sıralarını üretir")
    p.add_argument("klasor", type=Path)
    veri = cikar(p.parse_args().klasor)
    otobus.DURAK_SIRA_DOSYA.write_text(
        "{\n" + ",\n".join(f"{json.dumps(h)}: {json.dumps(v, separators=(',', ':'))}" for h, v in veri.items()) + "\n}\n",
        encoding="utf-8", newline="\n")
    print(f"{len(veri)} hat yazıldı: {otobus.DURAK_SIRA_DOSYA}")
