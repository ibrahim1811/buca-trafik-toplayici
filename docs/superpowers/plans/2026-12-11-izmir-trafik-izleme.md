# İzmir Trafik İzleme Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Şehir geneli karo trafik toplama, yol ağı hız tabloları, A→B araba/otobüs rota motoru.
**Architecture:** Karo → hücre hız dizileri (Releases) → OSM kenar × kova hız tablosu (Releases + Firebase) → zaman bağımlı A*. ESHOT tüm hatlar → hat tabloları → otobüs ağı rotası.
**Tech Stack:** Python 3.12, numpy, requests, mapbox-vector-tile, firebase-admin, gh CLI, GitHub Actions.
**Spec:** `docs/superpowers/specs/2026-12-11-izmir-trafik-izleme-design.md`

## Global Constraints
- bbox 38.05–38.75 / 26.70–27.55, z13, stil `absolute`, 15 dk, 06–24, karo sınırı 45.000/gün
- Hücre ≈ 32 px; hız uint8 (255 yok, 254 kapalı)
- Firebase'e ham veri yok; gece yazma < 300 belge
- Tüm Releases işlemleri `collector/arsiv.py` üzerinden (`gh release`)

## Review Focus
- Boş/404 karo → atlanır, tur sürer → A1 `test_bos_karo`
- Hücre kaydı yalnız büyür, eski indeksler değişmez → A1 `test_hucre_kaydi_ekleme`
- Release yoksa oluşturulur, varsa üzerine eklenir → A2 `test_release_olustur`
- Kopuk graf / erişilemeyen hedef → rota motoru `None`, çökme yok → C1 `test_ulasilamaz`
- Hız verisi olmayan kenar → maxspeed varsayılanı → B2 `test_veri_yok_maxspeed`

---
### A1: Karo indirme ve hücreleme — `collector/karo.py`, `tests/test_karo.py`, fixture `tests/veri/buca_z13.pbf`
- `karolar(bbox, z) -> list[tuple[int,int]]`, `indir(xy_listesi, sayac_fn, paralel=8) -> dict[(x,y), bytes|None]`
- `ornekle(pbf: bytes, x, y, z) -> list[(anahtar:str, hiz:int, road_type:str, enlem, boylam)]`
- `HucreKaydi` (`ekle_veya_bul(anahtar, enlem, boylam, tip) -> int`, `json` yükle/kaydet), `goruntu(ornekler, kayit) -> np.ndarray[uint8]`
### A2: Arşiv ve bulut bağlama — `collector/arsiv.py`, `bulut.py`, workflow `contents: write`, `tests/test_arsiv.py`
- `yukle(tag, dosya)`, `indir(tag, desen, hedef_klasor)`, release yoksa oluştur
- bulut: karo turu 15 dk; çalışma sonunda `HHMM.npz` (tüm turlar) + `hucreler.json` yükle; `bos.json` ilk taramada
### A3: İlçe özeti (gece) — `collector/ilce.py`, `karo_gece.py`, `.github/workflows/karo-gece.yml`, `tests/test_ilce.py`
- serbest hız (p90, `serbest.npy` release), ilçe × 15 dk {ort_hiz, oran}; Firebase `trafik_ilce/{tarih}`
### B1: OSM yol ağı — `ag_kur.py`, `collector/ag.py`, `tests/test_ag.py`
- Overpass → `Ag` (dugum_enlem, dugum_boylam, kenar_u, kenar_v, uzunluk, maxspeed, sinif, ad_indeksi, adlar), `kaydet/yukle npz`, release `ag-v1`
### B2: Hücre→kenar ve hız tablosu — `collector/hiz.py`, `karo_gece.py`, `tests/test_hiz.py`
- `eslestir(ag, hucre_konumlari, maks_m=20) -> np.ndarray[int32]` (−1 yok); `tablo_guncelle(tablo[kenar,7,36], gun, goruntuler, eslesme)`; `hiz(tablo, kenar, gun, dilim)` + maxspeed varsayılanı; Firebase `trafik_hiz/{bolge}_{gun}`; release `hiz-guncel`
### C1: Rota motoru — `collector/yonlendirme.py`, `nasil.py`, `tests/test_yonlendirme.py`
- `rota(ag, tablo, bas, bit, kalkis: datetime, amac: "hizli"|"kisa"|"az_trafik") -> dict|None` (süre, mesafe, yol adları, kenarlar); `en_iyi_cikis(ag, tablo, bas, bit, gun) -> list`; CLI
### C2: Kalibrasyon — `collector/hiz.py` (`kalibrasyon(...)`), `tests/test_hiz.py`
- sabit yer TomTom ölçümleri vs motor → sınıf katsayısı
### D1: ESHOT genel toplayıcı — `eshot_genel.py`, `.github/workflows/eshot-genel.yml`, `tests/test_eshot_genel.py`
- tüm hatlar tur tur; ham `HHMM.json.gz` → release `eshot-YYYY-MM-DD`; zincirleme
### D2: Hat tabloları (gece) — `collector/hat_tablo.py`, `tests/test_hat_tablo.py`
- hat-yön × (gün tipi, saat): aralık, durak-arası süre; Firebase `trafik_hat/{hat}_{yon}`
### D3: Otobüs rotası — `collector/otobus_ag.py`, `nasil.py --otobus`, `tests/test_otobus_ag.py`
- durak/hat/aktarma/yürüme grafı, ≤ 2 aktarma, kapıdan kapıya süre

Her görev: test yaz → FAIL → uygula → PASS → commit → push.
