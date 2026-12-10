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


def sonraki_hizali(an: datetime, aralik_dk: int) -> datetime:
    gun_basi = an.replace(hour=0, minute=0, second=0, microsecond=0)
    gecen = (an - gun_basi).total_seconds()
    adim = aralik_dk * 60
    n = int(gecen // adim) + 1
    return gun_basi + timedelta(seconds=n * adim)
