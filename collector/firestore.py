import json
import os
from datetime import datetime, timezone

import firebase_admin
from firebase_admin import credentials, firestore
from google.cloud.firestore import GeoPoint

from . import config as C
from . import storage


def baglan():
    if not firebase_admin._apps:
        icerik = os.getenv("FIREBASE_KEY_JSON", "").strip()
        if icerik:
            kimlik = credentials.Certificate(json.loads(icerik))
        else:
            kimlik = credentials.Certificate(os.getenv("FIREBASE_KEY_PATH") or str(C.KOK / "firebase-key.json"))
        firebase_admin.initialize_app(kimlik)
    return firestore.client()


class Yukleyici:
    def __init__(self, cfg: dict):
        self.db = baglan()
        self.cfg = cfg

    def _gun(self, tarih: str):
        return self.db.collection("trafik_gunler").document(tarih)

    def tomtom_yaz(self, kayit: dict):
        tarih, saat = kayit["ts"][:10], kayit["ts"][11:16].replace(":", "")
        self._gun(tarih).collection("tomtom").document(f"{saat}_{kayit['rota']}_{kayit.get('alternatif', 0)}").set(kayit)

    def gun_tomtom_oku(self, tarih: str) -> list[dict]:
        return [d.to_dict() for d in self._gun(tarih).collection("tomtom").stream()]

    def kova_oku(self, anahtar: str) -> dict | None:
        d = self.db.collection("trafik_kova").document(anahtar).get()
        return d.to_dict() if d.exists else None

    def kovalari_oku(self) -> dict:
        return {d.id: d.to_dict() for d in self.db.collection("trafik_kova").stream()}

    def kova_yaz(self, anahtar: str, doc: dict):
        self.db.collection("trafik_kova").document(anahtar).set(doc)

    def profil_yaz(self, anahtar: str, doc: dict):
        self.db.collection("trafik_profil").document(anahtar).set(doc)

    def profil_oku_hepsi(self) -> dict[str, dict]:
        return {d.id: d.to_dict() for d in self.db.collection("trafik_profil").stream()}

    def meta_oku(self) -> dict:
        d = self.db.collection("trafik_meta").document("oneri").get()
        return d.to_dict() if d.exists else {}

    def meta_yaz(self, alanlar: dict):
        self.db.collection("trafik_meta").document("oneri").set(alanlar, merge=True)

    def belge_yaz(self, kol: str, anahtar: str, doc: dict):
        self.db.collection(kol).document(anahtar).set(doc)

    def belge_birlestir(self, kol: str, anahtar: str, doc: dict):
        self.db.collection(kol).document(anahtar).set(doc, merge=True)

    def belge_oku(self, kol: str, anahtar: str) -> dict | None:
        d = self.db.collection(kol).document(anahtar).get()
        return d.to_dict() if d.exists else None

    def oneri_yaz(self, anahtar: str, doc: dict):
        self.db.collection("trafik_oneri").document(anahtar).set(doc)

    def araliklari_oku(self) -> dict:
        return {d.id: d.to_dict() for d in self.db.collection("trafik_aralik").stream()}

    def aralik_yaz(self, hy_id: str, doc: dict):
        self.db.collection("trafik_aralik").document(hy_id).set(doc)

    def yollar_oku(self) -> dict:
        return {d.id: (d.to_dict() or {}).get("yollar", {}) for d in self.db.collection("trafik_yollar").stream()}

    def yollar_yaz(self, yollar: dict):
        for rota, y in yollar.items():
            self.db.collection("trafik_yollar").document(rota).set({"yollar": y})

    def hat_yaz(self, kayit: dict):
        tarih, saat = kayit["ts"][:10], kayit["ts"][11:16].replace(":", "")
        self._gun(tarih).collection("hat_sure").document(f"{saat}_{kayit['id']}").set(kayit)
        if "duraklar" in kayit:
            self.db.collection("trafik_son").document(kayit["id"]).set(kayit)

    def son_hepsi_oku(self) -> list[dict]:
        return [d.to_dict() for d in self.db.collection("trafik_son").stream()]

    def son_hat_oku(self, hat: str) -> list[dict]:
        kol = self.db.collection("trafik_son")
        return [d.to_dict() for d in (kol.document(f"{hat}_{y}").get() for y in ("gidis", "donus")) if d.exists]

    def eshot_yaz(self, ts: str, konumlar: dict, duraklar: dict):
        tarih, saat = ts[:10], ts[11:16].replace(":", "")
        gun = self._gun(tarih)
        gun.collection("eshot_konum").document(saat).set({"ts": ts, "hatlar": konumlar})
        if duraklar:
            gun.collection("eshot_durak").document(saat).set({"ts": ts, "duraklar": duraklar})

    def ozet_guncelle(self, tarih: str, tomtom_kayitlari: list, konum_kayitlari: list, hat_kayitlari: list = ()):
        ref = self._gun(tarih)

        @firestore.transactional
        def islem(tx):
            snap = ref.get(transaction=tx)
            ozet = snap.to_dict() if snap.exists else storage.bos_ozet(tarih, self.cfg)
            storage.ozete_ekle(ozet, tomtom_kayitlari, konum_kayitlari, self.cfg, hat_kayitlari)
            tx.set(ref, ozet)

        islem(self.db.transaction())

    def kalibrasyonlari_oku(self) -> dict:
        from .kalibrasyon import SURUM
        belgeler = {d.id: d.to_dict() for d in self.db.collection("trafik_kalibrasyon").stream()}
        return {k: v for k, v in belgeler.items() if v.get("surum") == SURUM}

    def kalibrasyon_yaz(self, hy_id: str, doc: dict):
        self.db.collection("trafik_kalibrasyon").document(hy_id).set(doc)

    def gun_oku(self, tarih: str) -> tuple[list, list]:
        gun = self._gun(tarih)
        konum = []
        for d in gun.collection("eshot_konum").stream():
            v = d.to_dict()
            for hat, h in (v.get("hatlar") or {}).items():
                if "otobusler" in h:
                    konum.append({"ts": v["ts"], "hat": hat, "otobusler": h["otobusler"]})
        hat_sure = [d.to_dict() for d in gun.collection("hat_sure").stream()]
        return konum, hat_sure

    def statik_guncel_mi(self, gun_siniri: int = 7) -> bool:
        snap = self.db.collection("trafik_statik").document("meta").get()
        if not snap.exists:
            return False
        son = snap.to_dict().get("guncelleme")
        return bool(son) and (datetime.now(timezone.utc) - son).days < gun_siniri

    def statik_yaz(self, hatlar_statik: dict):
        """Firestore iç içe dizi kabul etmediği için güzergah noktaları GeoPoint listesi olarak yazılır."""
        statik = self.db.collection("trafik_statik")
        for hat, h in hatlar_statik["hatlar"].items():
            statik.document("hatlar").collection("liste").document(hat).set({
                **{k: v for k, v in h.items() if k != "guzergah"},
                "guzergah_gidis": [GeoPoint(e, b) for e, b in h["guzergah"]["gidis"]],
                "guzergah_donus": [GeoPoint(e, b) for e, b in h["guzergah"]["donus"]],
            })
        statik.document("duraklar").set({"sema_surumu": C.SEMA_SURUMU, "duraklar": hatlar_statik["duraklar"]})
        statik.document("meta").set({
            "sema_surumu": C.SEMA_SURUMU,
            "hatlar": sorted(hatlar_statik["hatlar"]),
            "guncelleme": datetime.now(timezone.utc),
        })


SAYAC_ZAMAN_ASIMI = 10


class FirestoreSayacDeposu:
    def __init__(self, db):
        self.db = db
        self.kol = db.collection("trafik_sayac")

    def oku(self, gun: str, ay: str) -> dict:
        g = self.kol.document(gun).get(retry=None, timeout=SAYAC_ZAMAN_ASIMI).to_dict() or {}
        a = self.kol.document(ay).get(retry=None, timeout=SAYAC_ZAMAN_ASIMI).to_dict() or {}
        return {
            "gunluk": g.get("gunluk", 0),
            "aylik": a.get("aylik", 0),
            "birakilan": g.get("birakilan", 0),
            "durdurulan": g.get("durdurulan", False),
        }

    def artir(self, gun: str, ay: str) -> None:
        toplu = self.db.batch()
        toplu.set(self.kol.document(gun), {"gunluk": firestore.Increment(1)}, merge=True)
        toplu.set(self.kol.document(ay), {"aylik": firestore.Increment(1)}, merge=True)
        toplu.commit(retry=None, timeout=SAYAC_ZAMAN_ASIMI)

    def yaz(self, gun: str, alanlar: dict) -> None:
        self.kol.document(gun).set(alanlar, merge=True)

    def karo_oku(self, gun: str) -> int:
        return int((self.kol.document(gun).get(retry=None, timeout=SAYAC_ZAMAN_ASIMI).to_dict() or {}).get("karo", 0))

    def karo_artir(self, gun: str, n: int) -> None:
        self.kol.document(gun).set({"karo": firestore.Increment(n)}, merge=True, retry=None, timeout=SAYAC_ZAMAN_ASIMI)
