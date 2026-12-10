import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from . import config as C
from . import eshot, otobus, storage, tomtom
from .http import BaglantiHatasi, LimitHatasi, hata_metni

log = logging.getLogger("toplayici")

DURUMLAR = {
    "durduruldu": "⏸ Durduruldu",
    "topluyor": "🟢 Topluyor",
    "gece": "🌙 Gece modu",
    "hata": "⚠ Hata",
    "baglanti_yok": "⚠ Bağlantı yok",
}


def _dk(saat: str) -> int:
    s, d = saat.split(":")
    return int(s) * 60 + int(d)


def calisma_saatinde(an: datetime, cfg: dict) -> bool:
    bas, bit = _dk(cfg["calisma_baslangic"]), _dk(cfg["calisma_bitis"])
    simdi = an.hour * 60 + an.minute
    if bas <= bit:
        return bas <= simdi < bit
    return simdi >= bas or simdi < bit


def sonraki_hizali(an: datetime, aralik_dk: int) -> datetime:
    gun_basi = an.replace(hour=0, minute=0, second=0, microsecond=0)
    gecen = (an - gun_basi).total_seconds()
    adim = aralik_dk * 60
    n = int(gecen // adim) + 1
    return gun_basi + timedelta(seconds=n * adim)


class Toplayici:
    def __init__(self):
        self.cfg = C.yukle()
        self.sayac = tomtom.Sayac(self.cfg)
        self.web = eshot.EshotWeb()
        self._dur = threading.Event()
        self._thread: threading.Thread | None = None
        self._havuz = ThreadPoolExecutor(max_workers=3, thread_name_prefix="sorgu")
        self._calisan: set = set()
        self._kilit = threading.Lock()
        self.durum = {
            "mod": "durduruldu",
            "mesaj": "",
            "sonraki_tomtom": None,
            "sonraki_eshot": None,
            "rotalar": {},
            "hatlar": {},
            "duraklar": {},
            "otobus": {},
            "eksik_hatlar": [],
            "uyari": None,
        }

    # ── durum ──────────────────────────────────────────────────────────────
    def _guncelle(self, **kw):
        with self._kilit:
            self.durum.update(kw)

    def anlik(self) -> dict:
        with self._kilit:
            d = dict(self.durum)
            d["rotalar"] = dict(d["rotalar"])
            d["hatlar"] = dict(d["hatlar"])
            d["duraklar"] = dict(d["duraklar"])
            d["otobus"] = dict(d["otobus"])
        d["kota"] = self.sayac.durum()
        return d

    def calisiyor(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def ayarlari_yenile(self):
        self.cfg = C.yukle()
        self.sayac.cfg = self.cfg

    # ── başlat / durdur ────────────────────────────────────────────────────
    def baslat(self):
        if self.calisiyor():
            return
        self.ayarlari_yenile()
        self._dur.clear()
        self._thread = threading.Thread(target=self._dongu, name="zamanlayici", daemon=True)
        self._thread.start()

    def durdur(self):
        self._dur.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._guncelle(mod="durduruldu", mesaj="", sonraki_tomtom=None, sonraki_eshot=None)
        log.info("Toplama durduruldu")

    def kapat(self):
        self.durdur()
        self._havuz.shutdown(wait=False, cancel_futures=True)

    # ── hazırlık ───────────────────────────────────────────────────────────
    def hazirlik(self):
        try:
            eshot.statik_indir(self.cfg.get("statik_guncelleme_gun", 7))
            eksik = eshot.hatlari_dogrula(self.cfg["hatlar"])
            self._guncelle(eksik_hatlar=eksik)
            if eksik:
                log.warning(f"Hat listesinde bulunamayan hatlar: {', '.join(eksik)}")
            storage.json_yaz(C.EXPORT / "hatlar_statik.json", eshot.hatlar_statik_olustur(self.cfg["hatlar"]))
            self.hazir = otobus.hazirla(self.cfg)
        except Exception as e:
            log.error(f"Statik veri hazırlanamadı: {hata_metni(e)}")
        self.eksik_koordinatlari_bul()

    def eksik_koordinatlari_bul(self):
        if not C.tomtom_anahtari():
            log.warning("TomTom API anahtarı yok; Ayarlar sekmesinden girin. ESHOT toplamaya devam eder.")
            return
        for ad, k in self.cfg["konumlar"].items():
            if k.get("enlem") is None or k.get("boylam") is None:
                self.konum_bul(ad)

    def konum_bul(self, ad: str) -> dict | None:
        cfg = C.yukle()
        k = cfg["konumlar"][ad]
        try:
            sonuc = tomtom.geocode(self.sayac, k["adres"])
        except Exception as e:
            log.error(f"{k['ad']} koordinatı bulunamadı: {hata_metni(e)}")
            return None
        if not sonuc:
            log.error(f"{k['ad']} adresi için sonuç yok: {k['adres']}")
            return None
        k.update(enlem=sonuc["enlem"], boylam=sonuc["boylam"], dogruluk=sonuc["dogruluk"], elle=False)
        C.kaydet(cfg)
        self.ayarlari_yenile()
        uyari = "" if sonuc["tam_mi"] else f" — UYARI: tam adres bulunamadı ({sonuc['dogruluk']}), kontrol edin"
        log.info(f"{k['ad']} konumu: {sonuc['enlem']}, {sonuc['boylam']} ({sonuc['bulunan_adres']}){uyari}")
        return sonuc

    # ── ana döngü ──────────────────────────────────────────────────────────
    def _dongu(self):
        log.info("Toplama başladı")
        self._guncelle(mod="topluyor", mesaj="Hazırlanıyor…")
        self.hazirlik()
        cfg = self.cfg
        an = C.simdi(cfg)
        sonraki_t = sonraki_hizali(an, cfg["tomtom_aralik_dk"])
        sonraki_e = sonraki_hizali(an, cfg["eshot_aralik_dk"])
        sonraki_o = sonraki_hizali(an, cfg["otobus_aralik_dk"])
        son_tik = an
        son_gunluk_kontrol = None
        self._guncelle(sonraki_tomtom=sonraki_t, sonraki_eshot=sonraki_e, mesaj="")
        if calisma_saatinde(an, cfg) and (sonraki_t - an).total_seconds() > 60:
            self._isle("tomtom", self._tomtom_turu, an.replace(second=0, microsecond=0))
        if calisma_saatinde(an, cfg) and (sonraki_o - an).total_seconds() > 60:
            self._isle("otobus", self._otobus_turu, an.replace(second=0, microsecond=0))

        while not self._dur.wait(1):
            cfg = self.cfg
            an = C.simdi(cfg)
            if (an - son_tik).total_seconds() > 90:
                log.warning(f"{int((an - son_tik).total_seconds() // 60)} dakika boşluk (bilgisayar uykuda olabilir), geriye dönük doldurulmuyor")
                sonraki_t = sonraki_hizali(an, cfg["tomtom_aralik_dk"])
                sonraki_e = sonraki_hizali(an, cfg["eshot_aralik_dk"])
                sonraki_o = sonraki_hizali(an, cfg["otobus_aralik_dk"])
            son_tik = an

            if son_gunluk_kontrol != an.date() and an.hour * 60 + an.minute >= 5:
                son_gunluk_kontrol = an.date()
                self._isle("gunluk", self._gunluk_isler, an)

            mesai = calisma_saatinde(an, cfg)
            with self._kilit:
                mod = self.durum["mod"]
            if not mesai:
                if mod != "gece":
                    log.info(f"Gece modu — {cfg['calisma_baslangic']}'da devam edecek")
                self._guncelle(mod="gece", mesaj=f"{cfg['calisma_baslangic']}'da devam edecek")
            elif mod == "gece":
                log.info("Gece modu bitti, toplama sürüyor")
                self._guncelle(mod="topluyor", mesaj="")

            if an >= sonraki_o:
                if mesai:
                    self._isle("otobus", self._otobus_turu, sonraki_o)
                sonraki_o = sonraki_hizali(an, cfg["otobus_aralik_dk"])
            if an >= sonraki_e:
                if mesai and cfg.get("eshot_canli", False):
                    self._isle("eshot", self._eshot_turu, sonraki_e)
                sonraki_e = sonraki_hizali(an, cfg["eshot_aralik_dk"])
            if an >= sonraki_t:
                if mesai:
                    self._isle("tomtom", self._tomtom_turu, sonraki_t)
                sonraki_t = sonraki_hizali(an, cfg["tomtom_aralik_dk"])
            self._guncelle(sonraki_tomtom=min(sonraki_t, sonraki_o), sonraki_eshot=sonraki_e if cfg.get("eshot_canli", False) else None)

    def _isle(self, ad: str, fn, *arg):
        with self._kilit:
            if ad in self._calisan:
                log.warning(f"Önceki {ad} turu hâlâ sürüyor, bu tur atlandı")
                return
            self._calisan.add(ad)

        def sar():
            try:
                fn(*arg)
            except Exception as e:
                log.exception(f"{ad} turunda beklenmeyen hata: {hata_metni(e)}")
                self._guncelle(mod="hata", mesaj=hata_metni(e))
            finally:
                with self._kilit:
                    self._calisan.discard(ad)

        self._havuz.submit(sar)

    def _baglanti_durumu(self, hatalar: list[Exception], toplam: int):
        with self._kilit:
            mod = self.durum["mod"]
        if toplam and len(hatalar) == toplam and all(isinstance(e, BaglantiHatasi) for e in hatalar):
            if mod != "baglanti_yok":
                log.warning("İnternet bağlantısı yok, bir sonraki turda tekrar denenecek")
            self._guncelle(mod="baglanti_yok", mesaj="Bir sonraki turda tekrar denenecek")
        elif mod in ("baglanti_yok", "hata"):
            log.info("Bağlantı geri geldi")
            self._guncelle(mod="topluyor", mesaj="")

    # ── ESHOT ──────────────────────────────────────────────────────────────
    def _eshot_turu(self, slot: datetime):
        cfg = self.cfg
        ts = C.iso(slot)
        hatalar, toplam = [], 0
        for hat in cfg["hatlar"]:
            toplam += 1
            try:
                otobusler, ham = eshot.hat_konumlari(hat)
                eshot.ornek_kaydet(f"hatotobuskonumlari_{hat}.json", ham)
                storage.satir_ekle("eshot_konum.jsonl", {"ts": ts, "hat": hat, "otobusler": otobusler, "ham": ham})
                with self._kilit:
                    self.durum["hatlar"][hat] = {"aktif": len(otobusler), "son": ts, "hata": None}
            except Exception as e:
                hatalar.append(e)
                storage.satir_ekle("eshot_konum.jsonl", {"ts": ts, "hat": hat, "hata": hata_metni(e)})
                with self._kilit:
                    onceki = self.durum["hatlar"].get(hat, {})
                    self.durum["hatlar"][hat] = {**onceki, "hata": hata_metni(e)}
                if not isinstance(e, BaglantiHatasi):
                    log.warning(f"Hat {hat}: {hata_metni(e)}")

        for durak in cfg.get("ev_duraklari", []):
            durak_id = int(durak["durak_id"])
            toplam += 1
            kayit = {"ts": ts, "durak_id": durak_id}
            try:
                otobusler, ham = eshot.durak_yaklasanlar(durak_id)
                kayit.update(otobusler=otobusler, ham=ham)
            except Exception as e:
                hatalar.append(e)
                kayit["hata"] = hata_metni(e)
            if cfg.get("eshot_web_kullan", True):
                try:
                    kayit["web"] = self.web.yaklasanlar(durak_id)
                except Exception as e:
                    kayit["web_hata"] = hata_metni(e)
            storage.satir_ekle("eshot_durak.jsonl", kayit)
            with self._kilit:
                self.durum["duraklar"][durak_id] = {**kayit, "ad": durak.get("ad", "")}
        self._baglanti_durumu(hatalar, toplam)

    # ── TomTom ─────────────────────────────────────────────────────────────
    def _tomtom_turu(self, slot: datetime):
        cfg = self.cfg
        ts = C.iso(slot)
        gun = ts[:10]
        konumlar = cfg["konumlar"]
        hatalar, toplam = [], 0
        for rota in [r for r in cfg["rotalar"] if r.get("aktif", True)]:
            a, b = konumlar.get(rota["baslangic"]), konumlar.get(rota["bitis"])
            if not a or not b or a.get("enlem") is None or b.get("enlem") is None:
                self._guncelle(uyari=f"{rota['id']}: koordinat eksik, rota atlandı")
                continue
            toplam += 1
            try:
                ozet, noktalar = tomtom.rota_sorgula(self.sayac, a, b)
                kayit = tomtom.rota_kaydi(rota["id"], ts, ozet, cfg["esikler"])
                storage.satir_ekle("tomtom.jsonl", kayit)
                if noktalar and not storage.geometri_var_mi(rota["id"], gun):
                    storage.geometri_kaydet(rota["id"], gun, noktalar)
                with self._kilit:
                    self.durum["rotalar"][rota["id"]] = kayit
            except (tomtom.KotaHatasi, tomtom.AnahtarYok) as e:
                toplam -= 1
                self._guncelle(uyari=str(e))
                log.warning(str(e))
                break
            except Exception as e:
                hatalar.append(e)
                storage.satir_ekle("tomtom.jsonl", {"ts": ts, "rota": rota["id"], "hata": hata_metni(e)})
                log.warning(f"TomTom {rota['id']}: {hata_metni(e)}")
        yaklasti = self.sayac.yaklasti_mi()
        if yaklasti:
            self._guncelle(uyari=yaklasti)
            log.warning(yaklasti)
        self._baglanti_durumu(hatalar, toplam)

    # ── otobüs hatları (TomTom, hat güzergahı üzerinden) ─────────────────────
    def _otobus_turu(self, slot: datetime):
        if not getattr(self, "hazir", None):
            self.hazir = otobus.hazirla(self.cfg)
        kayitlar = otobus.tur(self.cfg, self.sayac, self.hazir, slot)
        hatalar = []
        for k in kayitlar:
            storage.satir_ekle("tomtom_hat.jsonl", k)
            if "hata" in k:
                hatalar.append(k)
            else:
                with self._kilit:
                    self.durum["otobus"][k["id"]] = k
        if kayitlar and len(hatalar) == len(kayitlar):
            self._guncelle(uyari=f"Otobüs süreleri alınamadı: {hatalar[0]['hata']}")

    # ── günlük işler ───────────────────────────────────────────────────────
    def _gunluk_isler(self, an: datetime):
        dun = (an.date() - timedelta(days=1)).isoformat()
        if (C.RAW / dun).exists() and not (C.EXPORT / f"ozet_{dun}.json").exists():
            yol = storage.disa_aktar(dun, self.cfg)
            log.info(f"Dünün özeti otomatik dışa aktarıldı: {yol.name}")
        try:
            eshot.statik_indir(self.cfg.get("statik_guncelleme_gun", 7))
        except Exception as e:
            log.warning(f"Statik veri güncellenemedi: {hata_metni(e)}")
