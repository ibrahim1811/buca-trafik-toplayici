import pytest

from collector import http, tomtom


class Yanit:
    def __init__(self, kod, basliklar=None):
        self.status_code = kod
        self.headers = basliklar or {}
        self.ok = kod < 400
        self.text = ""

    def json(self):
        return {}

    def raise_for_status(self):
        pass


class Sayac:
    def __init__(self, izin=True):
        self.artis = 0
        self.izin = izin

    def izin_var_mi(self):
        return (self.izin, None if self.izin else "dolu")

    def artir(self):
        self.artis += 1


@pytest.fixture
def ortam(monkeypatch):
    saat = {"t": 1000.0}
    uykular = []

    def uyu(sn):
        uykular.append(sn)
        saat["t"] += sn

    monkeypatch.setattr(tomtom.time, "sleep", uyu)
    monkeypatch.setattr(tomtom.time, "monotonic", lambda: saat["t"])
    monkeypatch.setattr(tomtom, "_anahtar", lambda: "k")
    monkeypatch.setattr(tomtom, "_son_istek", 0.0)
    tomtom.tur_baslat()

    def kur(yanitlar):
        sira = list(yanitlar)

        def sahte(method, url, **kw):
            saat["t"] += 0.01
            y = sira.pop(0)
            if y.status_code == 429:
                raise http.LimitHatasi("HTTP 429", http.retry_after(y))
            return y

        monkeypatch.setattr(tomtom, "istek", sahte)

    return kur, uykular


def test_429_tekrar_ve_sayim(ortam):
    kur, uykular = ortam
    kur([Yanit(429), Yanit(429), Yanit(200)])
    s = Sayac()
    assert tomtom.cagir(s, "GET", "u").status_code == 200
    assert s.artis == 3
    assert [u for u in uykular if u >= 1] == [2, 5]


def test_retry_after_kullanilir(ortam):
    kur, uykular = ortam
    kur([Yanit(429, {"Retry-After": "7"}), Yanit(200)])
    tomtom.cagir(Sayac(), "GET", "u")
    assert 7 in uykular


def test_retry_after_ust_sinir(ortam):
    kur, uykular = ortam
    tomtom.tur_baslat(100)
    kur([Yanit(429, {"Retry-After": "99"}), Yanit(200)])
    tomtom.cagir(Sayac(), "GET", "u")
    assert 30 in uykular and 99 not in uykular


def test_retry_after_gecersiz(ortam):
    kur, uykular = ortam
    kur([Yanit(429, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}), Yanit(200)])
    tomtom.cagir(Sayac(), "GET", "u")
    assert 2 in uykular


def test_tekrarlar_bitince_limit(ortam):
    kur, _ = ortam
    kur([Yanit(429), Yanit(429), Yanit(429)])
    with pytest.raises(http.LimitHatasi):
        tomtom.cagir(Sayac(), "GET", "u")


def test_butce_asilinca_limit(ortam):
    kur, uykular = ortam
    tomtom.tur_baslat(5)
    kur([Yanit(429, {"Retry-After": "7"}), Yanit(200)])
    with pytest.raises(http.LimitHatasi):
        tomtom.cagir(Sayac(), "GET", "u")
    assert 7 not in uykular


def test_istekler_arasi_bosluk(ortam):
    kur, uykular = ortam
    kur([Yanit(200), Yanit(200)])
    s = Sayac()
    tomtom.cagir(s, "GET", "u")
    tomtom.cagir(s, "GET", "u")
    assert any(0.4 < u <= 0.5 for u in uykular)


def test_izin_yoksa_kota(ortam):
    kur, _ = ortam
    kur([Yanit(200)])
    with pytest.raises(tomtom.KotaHatasi):
        tomtom.cagir(Sayac(izin=False), "GET", "u")


def test_anahtar_reddi(ortam):
    kur, _ = ortam
    kur([Yanit(403)])
    with pytest.raises(tomtom.AnahtarYok):
        tomtom.cagir(Sayac(), "GET", "u")


def test_http_istek_429_hemen_firlatir(monkeypatch):
    cagri = []
    monkeypatch.setattr(http.requests, "request", lambda *a, **k: cagri.append(1) or Yanit(429, {"Retry-After": "3"}))
    with pytest.raises(http.LimitHatasi) as e:
        http.istek("GET", "u")
    assert len(cagri) == 1 and e.value.retry_after == 3


@pytest.mark.parametrize("deger", ["-5", "nan", "inf", "0"])
def test_retry_after_anlamsiz_none(deger):
    assert http.retry_after(Yanit(429, {"Retry-After": deger})) is None
