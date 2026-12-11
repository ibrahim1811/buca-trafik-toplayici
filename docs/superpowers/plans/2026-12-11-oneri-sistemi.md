# Öneri Sistemi Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sabit yerler için araba (alternatifli) + otobüs ölçümü, TomTom profili, ESHOT sefer aralığı ve gece öneri belgeleri.

**Architecture:** Toplayıcı yer listesinden araba rotaları üretir ve alternatifleri yol kimliğiyle kaydeder. Gece işi (`oneri_gece.py`) dünün kayıtlarını artımlı kova belgelerine ekler, bugünün TomTom profilini çeker, sefer aralıklarını günceller ve `trafik_oneri` belgelerini üretir.

**Tech Stack:** Python 3.12, requests, firebase-admin, numpy, pytest (yerel), GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-11-oneri-sistemi-design.md`

## Global Constraints
- Yer id'leri: `sirinyer`, `radikal`, `hasanaga`, `tinaztepe`, `evka1_pazar`; yön `git` (ev→hedef) / `don` (hedef→ev)
- Araba rotası id'si `{hedef}_{yon}`; `evka1_pazar` araba yok
- `tomtom_aralik_dk` 15, `otobus_aralik_dk` 20; hatlar + `304`
- Kova: gün 1–7 (`isoweekday`) × 30 dk dilim `"HH:MM"` (06:00–23:30); kova başına son 8 değer
- Kendi ölçüm eşiği n ≥ 3; araba en fazla 3, otobüs en fazla 5 seçenek; `en_iyi` her mod için 3
- Yürüme hızı 1,2 m/sn, kuş uçuşu × 1,3; varsayılan bekleme 600 sn
- Tüm TomTom çağrıları `tomtom.cagir` üzerinden

## Review Focus
- Profil de ölçüm de yoksa kova seçeneği üretilmemeli (boş liste, çökme yok) → Task 6 `test_veri_yok_bos`
- TomTom alternatif döndürmezse tek yolla devam → Task 2 `test_alternatifsiz`
- Gece gece yarısını geçen kayıtlar (23:45 ölçümü) doğru güne düşmeli → Task 4 `test_kova_anahtari_gun_siniri`
- ESHOT verisi olmayan hat için bekleme varsayılana düşmeli → Task 3 `test_aralik_yok_varsayilan`
- Firestore belge boyutu: tek öneri belgesi < 900 KB → Task 6 `test_belge_boyutu`

---

### Task 1: Yerler ve config

**Files:** Create `collector/yerler.py`; Modify `collector/config.py` (VARSAYILAN), `config.json`; Test `tests/test_yerler.py`

**Produces:**
- `VARSAYILAN["yerler"]`: liste `{id, ad, enlem, boylam, araba: bool, duraklar_git: [int], duraklar_don: [int]}` (spec tablosu; `duraklar_git` = `git` yönünde iniş, `duraklar_don` = `don` yönünde biniş)
- `yerler.araba_rotalari(cfg) -> list[dict]` → `{id, hedef, yon, a: {enlem, boylam}, b: {...}}` (ev = `cfg["konumlar"]["ev"]`)
- `yerler.yer(cfg, yer_id) -> dict`

- [ ] Test: 4 araba yeri × 2 = 8 rota; `sirinyer_git` a=ev b=sirinyer; `evka1_pazar` rotada yok; `hasanaga` `duraklar_don == [40739]`, `duraklar_git == [40740, 40742]`
- [ ] FAIL → uygula (config: aralıklar 15/20, `hatlar` + "304", `rotalar` kaldırılır) → PASS → commit

### Task 2: Araba alternatifleri ve yol kimliği

**Files:** Create `collector/yol.py`; Modify `collector/tomtom.py`, `bulut.py:tomtom_turu`, `collector/firestore.py:tomtom_yaz`; Test `tests/test_yol.py`

**Produces:**
- `yol.yol_id(noktalar: list[list[float]]) -> str` — polyline ~300 m aralıkla örneklenir, (lat, lon) 0.003'e yuvarlanır, ardışık tekrarlar atılır, sha1 ilk 10 hex
- `yol.etiket(talimatlar: list[dict]) -> str` — `street` adlarına göre toplam uzunluk, en uzun 2 ad " + " ile; ad yoksa "isimsiz yol"
- `tomtom.rota_alternatifleri(sayac, a: dict, b: dict, depart_at: str = "now") -> list[dict]` → her biri `{ozet, noktalar, talimatlar}`; params: `maxAlternatives=2`, `instructionsType=text`, `traffic=true`, `travelMode=car`, `computeTravelTimeFor=all`
- Araba kaydı = `rota_kaydi(...)` + `{alternatif: int, yol_id, etiket}`; Firestore belge id `{HHMM}_{rota}_{alternatif}`; özet yalnız alternatif 0

- [ ] Test: aynı polyline iki kez → aynı id; 50 m kaydırılmış nokta seti → aynı id; farklı yol → farklı id; `etiket` iki en uzun ad; `test_alternatifsiz` (TomTom tek route → tek kayıt)
- [ ] FAIL → uygula → PASS → commit

### Task 3: Sefer aralığı ve bekleme

**Files:** Create `collector/aralik.py`; Modify `collector/firestore.py`; Test `tests/test_aralik.py`

**Produces:**
- `aralik.ornekler(hazir: list[dict], konum_kayitlari: list[dict]) -> dict[str, dict[str, list[float]]]` — hat-yön → `kalibrasyon.kova` anahtarı (`hi_08`) → ardışık sefer geçişleri arası saniye (güzergahın orta noktası `uzunluk_m/2`, `kalibrasyon.seferler/gecis_zamani` ile); 90 dk üstü fark atılır
- `aralik.guncelle(mevcut: dict | None, yeni: dict, maks: int = 30) -> dict`
- `aralik.bekleme_sn(doc: dict | None, an: datetime) -> float` — kova medyanı / 2; kova yoksa `genel` medyanı / 2; hiç yoksa 600
- Firestore `trafik_aralik/{hat}_{yon}`: `Yukleyici.araliklari_oku() -> dict`, `aralik_yaz(hy_id, doc)`

- [ ] Test: 3 otobüs 10'ar dk arayla orta noktadan geçer → `hi_08` örnekleri [600, 600]; `bekleme_sn` = 300; `test_aralik_yok_varsayilan` = 600
- [ ] FAIL → uygula → PASS → commit

### Task 4: Artımlı kova birikimi

**Files:** Create `collector/kova.py`; Modify `collector/firestore.py`; Test `tests/test_kova.py`

**Produces:**
- `kova.anahtar(ts: str) -> tuple[str, str]` → (`"1"`–`"7"`, `"HH:MM"` 30 dk'ya aşağı yuvarlı)
- `kova.araba_ekle(doc: dict | None, kayit: dict) -> dict` — `{"degerler": {gun: {dilim: [sure_sn...]}}, rota, yol_id, etiket, mesafe_m}`; son 8
- `kova.hat_ekle(doc: dict | None, kayit: dict) -> dict` — `{"degerler": {gun: {dilim: [toplam_sn...]}}, "sekil": {gun: {dilim: [durak birikimli/toplam]}}, "duraklar": [{id, ad, enlem, boylam}]}`; `toplam_sn` = son durağın `su_an`
- Firestore `trafik_kova/araba_{rota}_{yol_id}` ve `trafik_kova/hat_{hat}_{yon}`: `kova_oku(anahtar)`, `kova_yaz(anahtar, doc)`, `gun_tomtom_oku(tarih) -> list[dict]`

- [ ] Test: 9 ekleme → 8 değer; `test_kova_anahtari_gun_siniri` (`2026-12-14T23:45:00+03:00` → ("1","23:30")); `07:44` → "07:30"; hat şekli 0..1 artan
- [ ] FAIL → uygula → PASS → commit

### Task 5: TomTom profili

**Files:** Create `collector/profil.py`; Modify `collector/otobus.py:sorgula` (`depart_at: str = "now"` parametresi); Test `tests/test_profil.py`

**Produces:**
- `profil.saatler(tarih: date, cfg) -> list[str]` — 06..23 saat başı ISO (`+03:00`), geçmişte kalanlar atılır
- `profil.topla(cfg, sayac, hazir, tarih: date, kalibrasyonlar) -> tuple[dict, dict]` → (`{"{rota}_{gun}_{HH}": [araba kayıtları]}`, `{"{hy_id}_{gun}_{HH}": otobus.kayit}`)
- Firestore `trafik_profil/araba_{rota}_{gun}_{HH}` (`{"alternatifler": [...]}`) ve `trafik_profil/hat_{hy_id}_{gun}_{HH}`; `profil_yaz(anahtar, doc)`, `profil_oku_hepsi() -> dict[str, dict]`

- [ ] Test (cagir monkeypatch): 18 saat × (8 rota + 14 hat-yön) sorgu; `depart_at` her sorguda saatle aynı; KotaHatasi → kalanlar atlanır, toplanan döner
- [ ] FAIL → uygula → PASS → commit

### Task 6: Öneri üretimi

**Files:** Create `collector/oneri.py`; Modify `collector/aktarma.py` (`secenekler(..., bekleme=None)`: `bekleme(hat, yon) -> float` aktarma beklemesi); Test `tests/test_oneri.py`

**Produces:**
- `oneri.araba_secenekleri(kova_doclari: list[dict], profiller: dict, rota: str, gun: str, dilim: str) -> list[dict]` — yol başına: n ≥ 3 → `{sure_sn: medyan, p80_sn, kaynak: "olcum", n}`; değilse profil (`{rota}_{gun}_{HH}` aynı yol_id) × yol oranı (`medyan(kendi/profil)`, yoksa 1) → `kaynak: "profil"`; ikisi de yoksa atla; süreye göre ilk 3
- `oneri.hat_kaydi(kova_doc, profil_kayit, gun, dilim) -> dict | None` — `aktarma` için `{hat, yon, ad, duraklar:[{id, ad, enlem, boylam, su_an}]}`; ölçüm n ≥ 3 → medyan toplam × şekil; değilse profil kaydı × hat oranı
- `oneri.otobus_secenekleri(hat_kayitlari, baslangic: dict, hedef_duraklar: list[int] | None, bitis: dict, araliklar, an) -> list[dict]` — başlangıç durakları = başlangıç koordinatına ≤ 500 m duraklar (veya verilen id'ler); kapıdan kapıya: yürüme + ilk bekleme + `aktarma.secenekler` (bekleme = `aralik.bekleme_sn`) + son yürüme; ilk 5
- `oneri.belge(hedef, yon, gun, kovalar: dict) -> dict` — spec sözleşmesi + `en_iyi`
- Kova dilimleri 06:00–23:30

- [ ] Test: 3 ölçüm → kaynak olcum medyan; 2 ölçüm + profil 900 + oran 1.1 → 990 profil; `test_veri_yok_bos`; kapıdan kapıya: 300 m yürüme (=325 sn) + bekleme 300 + yolculuk eklenir; `test_belge_boyutu` (7×36 kova tam dolu sentetik → json < 900 KB)
- [ ] FAIL → uygula → PASS → commit

### Task 7: Gece işi ve bağlama

**Files:** Create `oneri_gece.py`, `.github/workflows/oneri.yml`; Modify `.github/workflows/toplayici.yml` (00 saatinde `oneri.yml` da tetiklenir), `docs/veri_formati.md`; Test `tests/test_oneri_gece.py`

- `oneri_gece.py --tarih` (boş = dün): dünün tomtom + hat_sure → kova belgeleri; dünün eshot_konum → aralık; bugünün profili; tüm yer×yön×gün için `trafik_oneri/{hedef}_{yon}_{gun}`
- `oneri.yml`: workflow_dispatch, timeout 40, secrets aynı, `python oneri_gece.py`
- Deploy: `gh secret set TOPLAYICI_CONFIG` güncel config.json ile (yerler, 304, aralıklar)

- [ ] Test: sahte Yukleyici ile uçtan uca: 1 günlük sentetik kayıt → 5 yer × 2 yön × 7 gün belge yazılır; profil çağrısı monkeypatch
- [ ] FAIL → uygula → PASS → commit, push, `gh workflow run oneri.yml`, Firestore'da `trafik_oneri` belgelerini doğrula
