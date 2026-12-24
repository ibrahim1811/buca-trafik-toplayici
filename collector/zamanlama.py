from datetime import datetime, timedelta


def _dk(saat: str) -> int:
    s, d = saat.split(":")
    return int(s) * 60 + int(d)


def calisma_saatinde(an: datetime, cfg: dict) -> bool:
    bas, bit = _dk(cfg["calisma_baslangic"]), _dk(cfg["calisma_bitis"])
    simdi = an.hour * 60 + an.minute
    if bas <= bit:
        return bas <= simdi < bit
    return simdi >= bas or simdi < bit


def gun_orani(an: datetime, cfg: dict) -> float:
    bas, bit = _dk(cfg["calisma_baslangic"]), _dk(cfg["calisma_bitis"])
    toplam = (bit - bas) % 1440 or 1440
    gecen = (an.hour * 60 + an.minute - bas) % 1440
    return min(1.0, gecen / toplam) if gecen < toplam else 1.0


def yogun_gun_orani(an: datetime, cfg: dict) -> float:
    if gun_orani(an, cfg) >= 1.0:
        return 1.0
    bas, bit = _dk(cfg["calisma_baslangic"]), _dk(cfg["calisma_bitis"])
    yogun = [(_dk(a), _dk(b)) for a, b in cfg.get("yogun_saatler", [])]
    ek = cfg.get("yogun_agirlik", 1) - 1

    def agirlik(son: int) -> float:
        return son - bas + ek * sum(max(0, min(son, b) - max(bas, a)) for a, b in yogun)

    return agirlik(an.hour * 60 + an.minute) / agirlik(bit)


def butce_izni(kullanilan: int, gunluk_butce: int, an: datetime, cfg: dict, ileri_dk: int) -> bool:
    return kullanilan < gunluk_butce * gun_orani(an + timedelta(minutes=ileri_dk), cfg)


def tomtom_izni(kullanilan: int, gunluk_butce: int, gece_payi: int, an: datetime, cfg: dict, ileri_dk: int) -> bool:
    gece = min(gece_payi, gunluk_butce)
    return kullanilan < gece + (gunluk_butce - gece) * yogun_gun_orani(an + timedelta(minutes=ileri_dk), cfg)


def sonraki_hizali(an: datetime, aralik_dk: int) -> datetime:
    gun_basi = an.replace(hour=0, minute=0, second=0, microsecond=0)
    gecen = (an - gun_basi).total_seconds()
    adim = aralik_dk * 60
    n = int(gecen // adim) + 1
    return gun_basi + timedelta(seconds=n * adim)
