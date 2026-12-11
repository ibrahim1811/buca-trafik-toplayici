import logging
import math
import re
import time

import requests

log = logging.getLogger("toplayici")

ZAMAN_ASIMI = 10
BEKLEMELER = (2, 5)
UA = "BucaTrafikToplayici/1.0"


class BaglantiHatasi(Exception):
    pass


class LimitHatasi(Exception):
    def __init__(self, mesaj: str = "limit", retry_after: float | None = None):
        super().__init__(mesaj)
        self.retry_after = retry_after


def retry_after(yanit) -> float | None:
    try:
        sn = float(yanit.headers.get("Retry-After"))
    except (TypeError, ValueError):
        return None
    return sn if math.isfinite(sn) and sn > 0 else None


def maskele(metin: str) -> str:
    return re.sub(r"(key=)[^&\s]+", r"\1***", str(metin))


def istek(method: str, url: str, *, oturum: requests.Session | None = None, **kw) -> requests.Response:
    kw.setdefault("timeout", ZAMAN_ASIMI)
    kw.setdefault("headers", {}).setdefault("User-Agent", UA)
    yapan = oturum or requests
    son_hata = None
    for deneme in range(len(BEKLEMELER) + 1):
        try:
            yanit = yapan.request(method, url, **kw)
            if yanit.status_code == 429:
                raise LimitHatasi("HTTP 429", retry_after(yanit))
            if yanit.status_code >= 500:
                raise requests.HTTPError(f"HTTP {yanit.status_code}")
            return yanit
        except LimitHatasi:
            raise
        except requests.ConnectionError as e:
            son_hata = BaglantiHatasi(maskele(e))
        except requests.Timeout:
            son_hata = BaglantiHatasi("timeout")
        except requests.RequestException as e:
            son_hata = e
        if deneme < len(BEKLEMELER):
            time.sleep(BEKLEMELER[deneme])
    raise son_hata


def hata_metni(e: Exception) -> str:
    if isinstance(e, BaglantiHatasi):
        return "baglanti_yok" if "timeout" not in str(e) else "timeout"
    if isinstance(e, LimitHatasi):
        return "limit"
    return maskele(f"{type(e).__name__}: {e}")[:200]
