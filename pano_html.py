import argparse
import json
import os
from pathlib import Path

import numpy as np

from collector import ag, arsiv
from collector import config as C
from collector.pano import AG_SURUM
from pano_veri import kiyi, yol_geometrisi

KLASOR = C.KOK / "data" / "pano"
SABLON = C.KOK / "pano" / "sablon.html"
PROJE = "yolbulan"


def web_anahtari() -> str:
    anahtar = os.environ.get("FIREBASE_WEB_API_KEY") or (C.yukle() if (C.KOK / "config.json").exists() else {}).get("firebase_web_api_key")
    if not anahtar:
        raise SystemExit("FIREBASE_WEB_API_KEY ortam değişkeni ya da config.json'da firebase_web_api_key gerekli")
    return anahtar


def uret(cikti: Path) -> Path:
    if not (KLASOR / "ag.npz").exists():
        arsiv.indir(AG_SURUM, "ag.npz", KLASOR)
    a = ag.yukle(KLASOR / "ag.npz")
    yol = yol_geometrisi(a, np.arange(len(a.kenar_u)))
    kullanilan = sorted({x for x in yol["a"] if x > 0})
    yeni = {x: i for i, x in enumerate(kullanilan)}
    yol["a"] = [yeni.get(x, -1) for x in yol["a"]]
    yol["n"] = [a.adlar[x] for x in kullanilan]
    veri = {"ag": AG_SURUM, "yol": yol, "kiyi": kiyi(KLASOR / "kiyi.json"), "firebase": {"apiKey": web_anahtari(), "projectId": PROJE}}
    gomulu = json.dumps(veri, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = SABLON.read_text(encoding="utf-8").replace("/*GOMULU*/null", gomulu)
    cikti.parent.mkdir(parents=True, exist_ok=True)
    cikti.write_text(html, encoding="utf-8")
    return cikti


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cikti", default=str(KLASOR / "izmir-trafik.html"))
    yol = uret(Path(p.parse_args().cikti))
    print(yol, round(yol.stat().st_size / 1048576, 1), "MB")
