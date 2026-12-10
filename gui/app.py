import logging
import os
import queue
import threading
from datetime import datetime

import customtkinter as ctk

from collector import config as C
from collector import eshot, stops, storage
from collector.scheduler import DURUMLAR, Toplayici
from .widgets import SOLUK, Panel, RotaKarti

log = logging.getLogger("toplayici")

DURUM_RENK = {
    "topluyor": "#2e9e4f",
    "durduruldu": "#5c6370",
    "gece": "#3d5a99",
    "hata": "#d0342c",
    "baglanti_yok": "#d0342c",
}


class KuyrukHandler(logging.Handler):
    def __init__(self, q: queue.Queue):
        super().__init__()
        self.q = q

    def emit(self, record):
        self.q.put(self.format(record))


class Uygulama(ctk.CTk):
    def __init__(self, log_kuyrugu: queue.Queue):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title("Buca Trafik Toplayıcı")
        self.geometry("1040x820")
        self.minsize(900, 640)
        self.log_kuyrugu = log_kuyrugu
        self.log_satirlari: list[str] = []
        self.toplayici = Toplayici()
        self.tepsi = None
        self.durak_secimleri: dict[int, tuple[ctk.BooleanVar, dict]] = {}

        self._ust_bar()
        self.sekmeler = ctk.CTkTabview(self)
        self.sekmeler.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self._ana_ekran(self.sekmeler.add("Ana ekran"))
        self._ayarlar(self.sekmeler.add("Ayarlar"))

        self.protocol("WM_DELETE_WINDOW", self._kapatma_istegi)
        self.after(300, self._yenile)
        if self.toplayici.cfg.get("acilista_otomatik_baslat"):
            self.after(800, self._baslat_durdur)

    # ── üst bar ────────────────────────────────────────────────────────────
    def _ust_bar(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=16, pady=(14, 6))
        self.baslat_btn = ctk.CTkButton(bar, text="▶  Başlat", width=180, height=52,
                                        font=ctk.CTkFont(size=20, weight="bold"), command=self._baslat_durdur)
        self.baslat_btn.pack(side="left")
        self.durum_lbl = ctk.CTkLabel(bar, text=DURUMLAR["durduruldu"], corner_radius=10, height=40, width=170,
                                      fg_color=DURUM_RENK["durduruldu"], font=ctk.CTkFont(size=16, weight="bold"))
        self.durum_lbl.pack(side="left", padx=14)
        self.durum_mesaj = ctk.CTkLabel(bar, text="", text_color=SOLUK)
        self.durum_mesaj.pack(side="left")
        sag = ctk.CTkFrame(bar, fg_color="transparent")
        sag.pack(side="right")
        self.sayac_lbl = ctk.CTkLabel(sag, text="", font=ctk.CTkFont(family="Consolas", size=13), justify="right")
        self.sayac_lbl.pack(anchor="e")
        self.kota_lbl = ctk.CTkLabel(sag, text="", text_color=SOLUK, justify="right")
        self.kota_lbl.pack(anchor="e")

    # ── ana ekran ──────────────────────────────────────────────────────────
    def _ana_ekran(self, sekme):
        sekme.grid_columnconfigure((0, 1), weight=1)
        sekme.grid_rowconfigure(4, weight=1)

        self.uyari_lbl = ctk.CTkLabel(sekme, text="", text_color="#e0a31a", anchor="w", justify="left")
        self.uyari_lbl.grid(row=0, column=0, columnspan=2, sticky="ew", padx=6)

        self.konum_cerceve = ctk.CTkFrame(sekme, fg_color="#2b2f36", corner_radius=10)
        self.konum_lbl = ctk.CTkLabel(self.konum_cerceve, text="", anchor="w", justify="left")
        self.konum_lbl.pack(side="left", padx=12, pady=8)
        ctk.CTkButton(self.konum_cerceve, text="Ayarlarda düzelt", width=130, fg_color="#444",
                      command=lambda: self.sekmeler.set("Ayarlar")).pack(side="right", padx=6, pady=8)
        ctk.CTkButton(self.konum_cerceve, text="Doğru", width=80, command=self._konum_onayla).pack(side="right", padx=6)

        self.rota_kartlari: dict[str, RotaKarti] = {}
        self.kart_alani = ctk.CTkFrame(sekme, fg_color="transparent")
        self.kart_alani.grid(row=2, column=0, columnspan=2, sticky="ew")
        self._rota_kartlarini_kur()

        self.hat_panel = Panel(sekme, "Otobüs hatları — gidiş (şehre)")
        self.hat_panel.grid(row=3, column=0, sticky="nsew", padx=6, pady=6)
        self.durak_panel = Panel(sekme, "Otobüs hatları — dönüş (eve)")
        self.durak_panel.grid(row=3, column=1, sticky="nsew", padx=6, pady=6)

        self.log_kutu = ctk.CTkTextbox(sekme, font=ctk.CTkFont(family="Consolas", size=11), wrap="none")
        self.log_kutu.grid(row=4, column=0, columnspan=2, sticky="nsew", padx=6, pady=6)
        self.log_kutu.configure(state="disabled")

        alt = ctk.CTkFrame(sekme, fg_color="transparent")
        alt.grid(row=5, column=0, columnspan=2, sticky="ew", padx=6, pady=(0, 4))
        ctk.CTkButton(alt, text="Bugünü dışa aktar", command=self._disa_aktar).pack(side="left", padx=(0, 8))
        ctk.CTkButton(alt, text="Veri klasörünü aç", fg_color="#444", command=lambda: os.startfile(C.DATA)).pack(side="left", padx=8)
        ctk.CTkButton(alt, text="Firebase'e yükle (Aşama 2)", state="disabled").pack(side="left", padx=8)

    def _rota_kartlarini_kur(self):
        for w in self.kart_alani.winfo_children():
            w.destroy()
        self.rota_kartlari.clear()
        cfg = self.toplayici.cfg
        rotalar = [r for r in cfg["rotalar"] if r.get("aktif", True)]
        for i, r in enumerate(rotalar):
            a = cfg["konumlar"].get(r["baslangic"], {}).get("ad", r["baslangic"])
            b = cfg["konumlar"].get(r["bitis"], {}).get("ad", r["bitis"])
            kart = RotaKarti(self.kart_alani, r["id"], f"{a} → {b}")
            kart.grid(row=0, column=i, sticky="nsew", padx=6, pady=6)
            self.kart_alani.grid_columnconfigure(i, weight=1)
            self.rota_kartlari[r["id"]] = kart

    # ── ayarlar ────────────────────────────────────────────────────────────
    def _ayarlar(self, sekme):
        kaydir = ctk.CTkScrollableFrame(sekme)
        kaydir.pack(fill="both", expand=True)
        kaydir.grid_columnconfigure(1, weight=1)
        self.alanlar: dict[str, ctk.CTkEntry] = {}
        satir = [0]

        def baslik(metin):
            ctk.CTkLabel(kaydir, text=metin, font=ctk.CTkFont(size=15, weight="bold")).grid(
                row=satir[0], column=0, columnspan=3, sticky="w", pady=(14, 4))
            satir[0] += 1

        def alan(anahtar, etiket, deger, gizli=False, dugme=None):
            ctk.CTkLabel(kaydir, text=etiket).grid(row=satir[0], column=0, sticky="w", padx=(0, 10), pady=3)
            e = ctk.CTkEntry(kaydir, show="•" if gizli else "")
            e.insert(0, "" if deger is None else str(deger))
            e.grid(row=satir[0], column=1, sticky="ew", pady=3)
            if dugme:
                ctk.CTkButton(kaydir, text=dugme[0], width=140, command=dugme[1]).grid(row=satir[0], column=2, padx=6)
            self.alanlar[anahtar] = e
            satir[0] += 1

        cfg = self.toplayici.cfg
        baslik("TomTom")
        alan("anahtar", "API anahtarı", C.tomtom_anahtari(), gizli=True)
        alan("tomtom_gunluk_limit", "Günlük limit", cfg.get("tomtom_gunluk_limit"))
        alan("tomtom_aylik_limit", "Aylık limit (boş = yok)", cfg.get("tomtom_aylik_limit"))

        for ad, k in cfg["konumlar"].items():
            baslik(f"Konum: {k['ad']}")
            alan(f"{ad}.adres", "Adres", k["adres"], dugme=("Koordinatı bul", lambda a=ad: self._koordinat_bul(a)))
            alan(f"{ad}.enlem", "Enlem", k.get("enlem"))
            alan(f"{ad}.boylam", "Boylam", k.get("boylam"))

        baslik("Rotalar")
        self.rota_degiskenleri = {}
        for r in cfg["rotalar"]:
            v = ctk.BooleanVar(value=r.get("aktif", True))
            ctk.CTkCheckBox(kaydir, text=r["id"], variable=v).grid(row=satir[0], column=0, columnspan=2, sticky="w", pady=2)
            self.rota_degiskenleri[r["id"]] = v
            satir[0] += 1

        baslik("ESHOT")
        alan("hatlar", "Hatlar (virgülle)", ", ".join(cfg["hatlar"]))
        self.canli_var = ctk.BooleanVar(value=cfg.get("eshot_canli", False))
        ctk.CTkCheckBox(kaydir, text="ESHOT canlı otobüs konumlarını da topla (kapalıyken yalnızca TomTom kullanılır)",
                        variable=self.canli_var).grid(row=satir[0], column=0, columnspan=3, sticky="w", pady=3)
        satir[0] += 1
        self.web_var = ctk.BooleanVar(value=cfg.get("eshot_web_kullan", True))
        ctk.CTkCheckBox(kaydir, text="ESHOT 'Otobüsüm Nerede' sayfasından resmi kalan süreyi de al",
                        variable=self.web_var).grid(row=satir[0], column=0, columnspan=3, sticky="w", pady=3)
        satir[0] += 1

        baslik("Zamanlama")
        alan("tomtom_aralik_dk", "TomTom aralığı (dk)", cfg["tomtom_aralik_dk"])
        alan("otobus_aralik_dk", "Otobüs hattı aralığı (dk)", cfg["otobus_aralik_dk"])
        alan("eshot_aralik_dk", "ESHOT aralığı (dk)", cfg["eshot_aralik_dk"])
        alan("calisma_baslangic", "Çalışma başlangıcı", cfg["calisma_baslangic"])
        alan("calisma_bitis", "Çalışma bitişi", cfg["calisma_bitis"])
        self.oto_var = ctk.BooleanVar(value=cfg.get("acilista_otomatik_baslat", False))
        ctk.CTkCheckBox(kaydir, text="Açılışta otomatik başlat", variable=self.oto_var).grid(
            row=satir[0], column=0, columnspan=3, sticky="w", pady=3)
        satir[0] += 1

        baslik("Doluluk eşikleri (oran = şu an / trafiksiz)")
        for k in ("orta", "yogun", "cok_yogun"):
            alan(f"esik.{k}", f"{k} ≥", cfg["esikler"][k])

        baslik("Ev durağı")
        ctk.CTkButton(kaydir, text="Eve en yakın durakları bul", command=self._duraklari_bul).grid(
            row=satir[0], column=0, sticky="w", pady=4)
        satir[0] += 1
        self.durak_cerceve = ctk.CTkFrame(kaydir, fg_color="transparent")
        self.durak_cerceve.grid(row=satir[0], column=0, columnspan=3, sticky="ew")
        satir[0] += 1
        self._durak_listesi_ciz([dict(d, secili=True) for d in cfg.get("ev_duraklari", [])])

        ctk.CTkButton(kaydir, text="💾  Kaydet", height=40, command=self._kaydet).grid(
            row=satir[0], column=0, sticky="w", pady=(18, 10))
        self.kayit_lbl = ctk.CTkLabel(kaydir, text="", text_color=SOLUK)
        self.kayit_lbl.grid(row=satir[0], column=1, sticky="w", pady=(18, 10))

    def _durak_listesi_ciz(self, duraklar: list[dict]):
        for w in self.durak_cerceve.winfo_children():
            w.destroy()
        self.durak_secimleri.clear()
        if not duraklar:
            ctk.CTkLabel(self.durak_cerceve, text="Henüz durak seçilmedi.", text_color=SOLUK).pack(anchor="w")
        for d in duraklar:
            v = ctk.BooleanVar(value=d.get("secili", False))
            mesafe = f" — {d['mesafe_m']} m" if d.get("mesafe_m") is not None else ""
            ctk.CTkCheckBox(self.durak_cerceve, variable=v,
                            text=f"{d['durak_id']}  {d['ad']}{mesafe}  (hatlar: {', '.join(d.get('hatlar', []))})").pack(anchor="w", pady=2)
            self.durak_secimleri[d["durak_id"]] = (v, d)

    def _arka_planda(self, is_fn, bitince):
        def calis():
            sonuc = is_fn()
            self.after(0, lambda: bitince(sonuc))
        threading.Thread(target=calis, daemon=True).start()

    def _koordinat_bul(self, ad: str):
        adres = self.alanlar[f"{ad}.adres"].get().strip()
        cfg = C.yukle()
        cfg["konumlar"][ad]["adres"] = adres
        C.kaydet(cfg)
        if self.alanlar["anahtar"].get().strip() != C.tomtom_anahtari():
            C.tomtom_anahtari_yaz(self.alanlar["anahtar"].get())

        def bitti(sonuc):
            if not sonuc:
                self.kayit_lbl.configure(text="Koordinat bulunamadı, log paneline bakın.")
                return
            for k in ("enlem", "boylam"):
                self.alanlar[f"{ad}.{k}"].delete(0, "end")
                self.alanlar[f"{ad}.{k}"].insert(0, str(sonuc[k]))
            self.kayit_lbl.configure(text=f"Bulundu ({sonuc['dogruluk']}).")
        self._arka_planda(lambda: self.toplayici.konum_bul(ad), bitti)

    def _duraklari_bul(self):
        try:
            enlem = float(self.alanlar["ev.enlem"].get().replace(",", "."))
            boylam = float(self.alanlar["ev.boylam"].get().replace(",", "."))
        except ValueError:
            self.kayit_lbl.configure(text="Önce ev koordinatını girin veya bulun.")
            return
        hatlar = [h.strip() for h in self.alanlar["hatlar"].get().split(",") if h.strip()]

        def is_():
            eshot.statik_indir()
            return stops.en_yakin_duraklar(enlem, boylam, hatlar)
        secili = {i for i, (v, _) in self.durak_secimleri.items() if v.get()}
        self._arka_planda(is_, lambda liste: self._durak_listesi_ciz(
            [dict(d, secili=d["durak_id"] in secili) for d in liste]))

    def _kaydet(self):
        cfg = C.yukle()
        a = self.alanlar
        try:
            def sayi(k, tip=int, bos_olur=False):
                v = a[k].get().strip().replace(",", ".")
                if not v and bos_olur:
                    return None
                return tip(v)
            for ad, k in cfg["konumlar"].items():
                yeni_enlem, yeni_boylam = sayi(f"{ad}.enlem", float, True), sayi(f"{ad}.boylam", float, True)
                if (yeni_enlem, yeni_boylam) != (k.get("enlem"), k.get("boylam")):
                    k["elle"] = True
                    k["dogruluk"] = "elle"
                    k["onaylandi"] = True
                k.update(adres=a[f"{ad}.adres"].get().strip(), enlem=yeni_enlem, boylam=yeni_boylam)
            cfg["tomtom_gunluk_limit"] = sayi("tomtom_gunluk_limit", int, True)
            cfg["tomtom_aylik_limit"] = sayi("tomtom_aylik_limit", int, True)
            cfg["tomtom_aralik_dk"] = max(1, sayi("tomtom_aralik_dk"))
            cfg["eshot_aralik_dk"] = max(1, sayi("eshot_aralik_dk"))
            cfg["otobus_aralik_dk"] = max(5, sayi("otobus_aralik_dk"))
            for k in ("calisma_baslangic", "calisma_bitis"):
                datetime.strptime(a[k].get().strip().replace("24:00", "23:59"), "%H:%M")
                cfg[k] = a[k].get().strip()
            for k in ("orta", "yogun", "cok_yogun"):
                cfg["esikler"][k] = sayi(f"esik.{k}", float)
        except ValueError as e:
            self.kayit_lbl.configure(text=f"Geçersiz değer: {e}")
            return
        cfg["hatlar"] = [h.strip() for h in a["hatlar"].get().split(",") if h.strip()]
        for r in cfg["rotalar"]:
            r["aktif"] = self.rota_degiskenleri[r["id"]].get()
        cfg["eshot_web_kullan"] = self.web_var.get()
        cfg["eshot_canli"] = self.canli_var.get()
        cfg["acilista_otomatik_baslat"] = self.oto_var.get()
        cfg["ev_duraklari"] = [
            {k: d[k] for k in ("durak_id", "ad", "enlem", "boylam", "hatlar") if k in d}
            for v, d in self.durak_secimleri.values() if v.get()
        ]
        C.kaydet(cfg)
        if a["anahtar"].get().strip() != C.tomtom_anahtari():
            C.tomtom_anahtari_yaz(a["anahtar"].get())
        self.toplayici.ayarlari_yenile()
        self._rota_kartlarini_kur()
        eksik = eshot.hatlari_dogrula(cfg["hatlar"]) if (C.STATIK / eshot.CSVLER["hatlar"]).exists() else []
        self.toplayici._guncelle(eksik_hatlar=eksik)
        self.kayit_lbl.configure(text="Kaydedildi." + (" Aralık değişikliği bir sonraki başlatmada hizalanır." if self.toplayici.calisiyor() else ""))
        log.info("Ayarlar kaydedildi")

    # ── eylemler ───────────────────────────────────────────────────────────
    def _baslat_durdur(self):
        if self.toplayici.calisiyor():
            self.baslat_btn.configure(state="disabled")
            self._arka_planda(self.toplayici.durdur, lambda _: self.baslat_btn.configure(state="normal"))
        else:
            self.toplayici.baslat()

    def _konum_onayla(self):
        cfg = C.yukle()
        cfg["konumlar"]["ev"]["onaylandi"] = True
        C.kaydet(cfg)
        self.toplayici.ayarlari_yenile()

    def _disa_aktar(self):
        def bitti(yol):
            log.info(f"Özet dışa aktarıldı: {yol}")
        self._arka_planda(lambda: storage.disa_aktar(None, C.yukle()), bitti)

    # ── periyodik yenileme ─────────────────────────────────────────────────
    def _yenile(self):
        try:
            self._loglari_al()
            self._ekrani_guncelle()
        finally:
            self.after(500, self._yenile)

    def _loglari_al(self):
        yeni = []
        while True:
            try:
                yeni.append(self.log_kuyrugu.get_nowait())
            except queue.Empty:
                break
        if not yeni:
            return
        self.log_satirlari = (self.log_satirlari + yeni)[-200:]
        alt_mi = self.log_kutu.yview()[1] > 0.98
        self.log_kutu.configure(state="normal")
        self.log_kutu.delete("1.0", "end")
        self.log_kutu.insert("end", "\n".join(self.log_satirlari))
        self.log_kutu.configure(state="disabled")
        if alt_mi:
            self.log_kutu.see("end")

    def _ekrani_guncelle(self):
        d = self.toplayici.anlik()
        calisiyor = self.toplayici.calisiyor()
        mod = d["mod"] if calisiyor else "durduruldu"
        self.baslat_btn.configure(text="⏹  Durdur" if calisiyor else "▶  Başlat",
                                  fg_color="#b23b3b" if calisiyor else ("#3a7ebf", "#1f538d"))
        self.durum_lbl.configure(text=DURUMLAR[mod], fg_color=DURUM_RENK[mod])
        self.durum_mesaj.configure(text=d["mesaj"] if calisiyor else "")

        simdi = C.simdi()
        def geri_say(hedef):
            if not hedef or not calisiyor or mod == "gece":
                return "--:--"
            s = max(0, int((hedef - simdi).total_seconds()))
            return f"{s // 60:02d}:{s % 60:02d}"
        metin = f"Sonraki TomTom sorgusu: {geri_say(d['sonraki_tomtom'])}"
        if self.toplayici.cfg.get("eshot_canli"):
            metin += f"\nSonraki ESHOT sorgusu: {geri_say(d['sonraki_eshot'])}"
        self.sayac_lbl.configure(text=metin)
        k, cfg = d["kota"], self.toplayici.cfg
        aylik_limit = f" / {cfg['tomtom_aylik_limit']}" if cfg.get("tomtom_aylik_limit") else ""
        self.kota_lbl.configure(text=f"TomTom: Bugün {k['gunluk']} / {cfg.get('tomtom_gunluk_limit') or '∞'} — "
                                     f"Bu ay {k['aylik']:,}{aylik_limit}".replace(",", "."))

        uyarilar = []
        if not C.tomtom_anahtari():
            uyarilar.append("⚠ TomTom API anahtarı yok — Ayarlar sekmesinden girin.")
        if d["eksik_hatlar"]:
            uyarilar.append(f"⚠ Hat listesinde bulunamayan hatlar: {', '.join(d['eksik_hatlar'])}")
        if d["uyari"]:
            uyarilar.append(f"⚠ {d['uyari']}")
        self.uyari_lbl.configure(text="\n".join(uyarilar))

        ev = cfg["konumlar"]["ev"]
        if ev.get("enlem") is not None and not ev.get("onaylandi"):
            tam = ev.get("dogruluk") in ("Point Address", "Address Range", "POI", "elle")
            ek = "" if tam else f"  ⚠ tam adres bulunamadı ({ev.get('dogruluk')})"
            self.konum_lbl.configure(text=f"Ev konumu: {ev['enlem']}, {ev['boylam']} — doğru mu?{ek}")
            if not self.konum_cerceve.winfo_ismapped():
                self.konum_cerceve.grid(row=1, column=0, columnspan=2, sticky="ew", padx=6, pady=4)
        elif self.konum_cerceve.winfo_ismapped():
            self.konum_cerceve.grid_forget()

        for rid, kart in self.rota_kartlari.items():
            kart.guncelle(d["rotalar"].get(rid))

        self.hat_panel.yaz(self._otobus_metni(d, cfg, "gidis"))
        self.durak_panel.yaz(self._otobus_metni(d, cfg, "donus"))

    @staticmethod
    def _otobus_metni(d: dict, cfg: dict, yon: str) -> str:
        satirlar = []
        for hat in cfg["hatlar"]:
            k = d["otobus"].get(f"{hat}_{yon}")
            if not k:
                satirlar.append(f"{hat:>4}  —")
                continue
            o = k["otobus"]
            su_an, normal = round(o["su_an_sn"] / 60), round((o.get("normal_sn") or o["su_an_sn"]) / 60)
            fark = su_an - normal
            isaret = f" (+{fark})" if fark > 0 else (f" ({fark})" if fark < 0 else "")
            satirlar.append(f"{hat:>4}  {su_an:>3} dk{isaret:<6} normalde {normal} dk  ·  {k['ad'][:34]}")
            ev = k.get("ev_duragi")
            if ev:
                if yon == "gidis":
                    satirlar.append(f"        {ev['ad']} durağından binince {round(ev['sonra_su_an_sn'] / 60)} dk ({ev['sonra_durak']} durak)")
                else:
                    satirlar.append(f"        {ev['ad']} durağına kadar {round(ev['kadar_su_an_sn'] / 60)} dk ({ev['kadar_durak']} durak)")
        son = max((k["ts"] for k in d["otobus"].values()), default="")
        satirlar.append(f"\nSon güncelleme: {son[11:16] or '--:--'}  ·  TomTom otobüs modu + durak kaybı tahmini")
        return "\n".join(satirlar)

    # ── kapatma / tepsi ────────────────────────────────────────────────────
    def _kapatma_istegi(self):
        if not self.toplayici.calisiyor():
            self._tamamen_kapat()
            return
        pencere = ctk.CTkToplevel(self)
        pencere.title("Kapat")
        pencere.geometry("440x150")
        pencere.transient(self)
        pencere.grab_set()
        ctk.CTkLabel(pencere, text="Toplama devam ediyor.\nSimge durumuna küçültülsün mü, tamamen kapatılsın mı?").pack(pady=16)
        dugmeler = ctk.CTkFrame(pencere, fg_color="transparent")
        dugmeler.pack()
        def kucult():
            pencere.destroy()
            self._simge_durumuna()
        def kapat():
            pencere.destroy()
            self._tamamen_kapat()
        ctk.CTkButton(dugmeler, text="Küçült", width=110, command=kucult).pack(side="left", padx=6)
        ctk.CTkButton(dugmeler, text="Kapat", width=110, fg_color="#b23b3b", command=kapat).pack(side="left", padx=6)
        ctk.CTkButton(dugmeler, text="Vazgeç", width=110, fg_color="#444", command=pencere.destroy).pack(side="left", padx=6)

    def _simge_durumuna(self):
        try:
            import pystray
            from PIL import Image, ImageDraw
        except ImportError:
            self.iconify()
            return
        resim = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        ImageDraw.Draw(resim).ellipse((6, 6, 58, 58), fill=(46, 158, 79))

        def goster(icon, _=None):
            icon.stop()
            self.tepsi = None
            self.after(0, self.deiconify)

        def cik(icon, _=None):
            icon.stop()
            self.tepsi = None
            self.after(0, self._tamamen_kapat)

        self.tepsi = pystray.Icon("buca_trafik", resim, "Buca Trafik Toplayıcı",
                                  menu=pystray.Menu(pystray.MenuItem("Göster", goster, default=True),
                                                    pystray.MenuItem("Kapat", cik)))
        self.withdraw()
        self.tepsi.run_detached()

    def _tamamen_kapat(self):
        if self.tepsi:
            self.tepsi.stop()
        self.toplayici.kapat()
        self.destroy()
