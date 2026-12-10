import customtkinter as ctk

from collector import hesap

SOLUK = "#8a8f98"


class RotaKarti(ctk.CTkFrame):
    def __init__(self, master, rota_id: str, baslik: str):
        super().__init__(master, corner_radius=12)
        self.rota_id = rota_id
        ctk.CTkLabel(self, text=baslik, font=ctk.CTkFont(size=14, weight="bold")).grid(row=0, column=0, sticky="w", padx=14, pady=(12, 0))
        self.seviye = ctk.CTkLabel(self, text="—", corner_radius=8, fg_color="#3a3f47", width=90, font=ctk.CTkFont(size=12, weight="bold"))
        self.seviye.grid(row=0, column=1, sticky="e", padx=14, pady=(12, 0))
        self.ana = ctk.CTkLabel(self, text="Veri bekleniyor…", font=ctk.CTkFont(size=24, weight="bold"))
        self.ana.grid(row=1, column=0, columnspan=2, sticky="w", padx=14, pady=(6, 0))
        self.alt = ctk.CTkLabel(self, text="", text_color=SOLUK)
        self.alt.grid(row=2, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 12))
        self.grid_columnconfigure(0, weight=1)

    def guncelle(self, kayit: dict | None):
        if not kayit:
            return
        su_an = hesap.dakika(kayit.get("su_an_sn"))
        normal = hesap.dakika(kayit.get("normal_sn"))
        gecikme = hesap.dakika(kayit.get("gecikme_sn")) or 0
        seviye = kayit.get("seviye")
        self.ana.configure(text=f"Şu an {su_an} dk — normalde {normal} dk")
        mesafe = (kayit.get("mesafe_m") or 0) / 1000
        self.alt.configure(text=f"Gecikme: +{gecikme} dk  ·  {mesafe:.1f} km  ·  oran {kayit.get('oran')}  ·  son güncelleme {kayit['ts'][11:16]}")
        if seviye:
            self.seviye.configure(text=f"{hesap.SEVIYE_EMOJI[seviye]} {hesap.SEVIYE_ETIKET[seviye]}", fg_color=hesap.SEVIYE_RENK[seviye])


class Panel(ctk.CTkFrame):
    def __init__(self, master, baslik: str):
        super().__init__(master, corner_radius=12)
        ctk.CTkLabel(self, text=baslik, font=ctk.CTkFont(size=14, weight="bold")).pack(anchor="w", padx=14, pady=(10, 4))
        self.govde = ctk.CTkLabel(self, text="—", justify="left", anchor="w", font=ctk.CTkFont(family="Consolas", size=12))
        self.govde.pack(fill="x", anchor="w", padx=14, pady=(0, 12))

    def yaz(self, metin: str):
        if self.govde.cget("text") != metin:
            self.govde.configure(text=metin)
