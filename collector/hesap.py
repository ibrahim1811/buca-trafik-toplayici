import math

SEVIYELER = ("akici", "orta", "yogun", "cok_yogun")

SEVIYE_ETIKET = {
    "akici": "akıcı",
    "orta": "orta",
    "yogun": "yoğun",
    "cok_yogun": "çok yoğun",
}

SEVIYE_RENK = {
    "akici": "#2e9e4f",
    "orta": "#d4b11c",
    "yogun": "#e07b1a",
    "cok_yogun": "#d0342c",
}

SEVIYE_EMOJI = {"akici": "🟢", "orta": "🟡", "yogun": "🟠", "cok_yogun": "🔴"}


def oran(su_an_sn: float, trafiksiz_sn: float) -> float | None:
    if not trafiksiz_sn:
        return None
    return round(su_an_sn / trafiksiz_sn, 3)


def seviye(oran_degeri: float | None, esikler: dict) -> str | None:
    if oran_degeri is None:
        return None
    if oran_degeri >= esikler["cok_yogun"]:
        return "cok_yogun"
    if oran_degeri >= esikler["yogun"]:
        return "yogun"
    if oran_degeri >= esikler["orta"]:
        return "orta"
    return "akici"


def dakika(sn: float | None) -> int | None:
    return None if sn is None else round(sn / 60)


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def koordinat(deger) -> float:
    return float(str(deger).replace(",", "."))
