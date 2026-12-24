import json
import os
import sys
import threading
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv, set_key

KOK = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
CONFIG_YOLU = KOK / "config.json"
ENV_YOLU = KOK / ".env"
DATA = KOK / "data"
RAW = DATA / "raw"
GEOMETRI = DATA / "geometri"
EXPORT = DATA / "export"
SAYAC_YOLU = DATA / "sayac.json"
STATIK = KOK / "static"
LOGS = KOK / "logs"
DOCS = KOK / "docs"
ORNEK_YANITLAR = DOCS / "ornek_yanitlar"

SEMA_SURUMU = 1

VARSAYILAN = {
    "sema_surumu": SEMA_SURUMU,
    "konumlar": {
        "ev": {
            "ad": "Ev",
            "adres": "",
            "enlem": None,
            "boylam": None,
            "elle": False,
            "dogruluk": None,
        },
        "sirinyer": {
            "ad": "Şirinyer Aktarma Merkezi",
            "adres": "Şirinyer Aktarma Merkezi, Buca, İzmir",
            "enlem": None,
            "boylam": None,
            "elle": False,
            "dogruluk": None,
        },
    },
    "yerler": [
        {"id": "sirinyer", "ad": "Şirinyer Aktarma", "enlem": 38.3905, "boylam": 27.1483, "araba": True,
         "duraklar_git": [41172, 41173, 41174, 41175, 41176, 41177, 41178, 41309, 41310], "duraklar_don": [41172, 41173, 41174, 41175, 41176, 41177, 41178, 41309, 41310]},
        {"id": "radikal", "ad": "Şirinyer Radikal", "enlem": 38.3909, "boylam": 27.1594, "araba": True,
         "duraklar_git": [40012, 40014], "duraklar_don": [40013]},
        {"id": "hasanaga", "ad": "Hasanağa Bahçesi", "enlem": 38.3823, "boylam": 27.1758, "araba": True,
         "duraklar_git": [40740, 40742], "duraklar_don": [40739]},
        {"id": "tinaztepe", "ad": "DEÜ Tınaztepe Yerleşkesi", "enlem": 38.3685, "boylam": 27.2108, "araba": True,
         "duraklar_git": [41336, 40894, 41416], "duraklar_don": [41336, 40894, 41416]},
        {"id": "evka1_pazar", "ad": "Evka 1 Pazaryeri", "enlem": 38.3992, "boylam": 27.1979, "araba": False,
         "duraklar_git": [40653], "duraklar_don": [40652]},
    ],
    "hatlar": ["875", "285", "284", "866", "104", "465", "304"],
    "ev_duraklari": [],
    "tomtom_aralik_dk": 15,
    "karo_aralik_dk": 15,
    "karo_gunluk_limit": 45000,
    "karo_topla": True,
    "eshot_aralik_dk": 1,
    "otobus_aralik_dk": 20,
    "eshot_canli": False,
    "kalibrasyon_topla": True,
    "calisma_baslangic": "06:00",
    "calisma_bitis": "24:00",
    "saat_dilimi": "Europe/Istanbul",
    "esikler": {"orta": 1.15, "yogun": 1.40, "cok_yogun": 1.80},
    "tomtom_gunluk_limit": 2000,
    "tomtom_aylik_limit": None,
    "tomtom_aylik_kota": 20000,
    "karo_aylik_kota": 200000,
    "kota_gun": 31,
    "profil_bolum": 3,
    "yogun_saatler": [["07:00", "10:00"], ["17:00", "20:00"]],
    "yogun_agirlik": 3,
    "yazma_hata_esigi": 3,
    "eshot_web_kullan": True,
    "statik_guncelleme_gun": 7,
    "acilista_otomatik_baslat": False,
}

_kilit = threading.RLock()


def _birlestir(varsayilan, mevcut):
    sonuc = dict(varsayilan)
    for k, v in mevcut.items():
        if isinstance(v, dict) and isinstance(sonuc.get(k), dict):
            sonuc[k] = _birlestir(sonuc[k], v)
        else:
            sonuc[k] = v
    return sonuc


def yukle() -> dict:
    with _kilit:
        if CONFIG_YOLU.exists():
            mevcut = json.loads(CONFIG_YOLU.read_text(encoding="utf-8"))
            return _birlestir(VARSAYILAN, mevcut)
        kaydet(VARSAYILAN)
        return json.loads(json.dumps(VARSAYILAN))


def kaydet(cfg: dict) -> None:
    with _kilit:
        gecici = CONFIG_YOLU.with_suffix(".tmp")
        gecici.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(gecici, CONFIG_YOLU)


def tomtom_anahtari() -> str:
    load_dotenv(ENV_YOLU, override=True)
    return os.getenv("TOMTOM_API_KEY", "").strip()


def tomtom_anahtari_yaz(anahtar: str) -> None:
    ENV_YOLU.touch(exist_ok=True)
    set_key(str(ENV_YOLU), "TOMTOM_API_KEY", anahtar.strip(), quote_mode="never")
    os.environ["TOMTOM_API_KEY"] = anahtar.strip()


def tz(cfg: dict | None = None) -> ZoneInfo:
    return ZoneInfo((cfg or {}).get("saat_dilimi", "Europe/Istanbul"))


def simdi(cfg: dict | None = None) -> datetime:
    return datetime.now(tz(cfg))


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def klasorleri_olustur() -> None:
    for p in (RAW, GEOMETRI, EXPORT, STATIK, LOGS, ORNEK_YANITLAR):
        p.mkdir(parents=True, exist_ok=True)
