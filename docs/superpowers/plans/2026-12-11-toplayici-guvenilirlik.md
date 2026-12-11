# Toplayıcı Güvenilirliği Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bulut toplayıcı kendini zincirlesin, TomTom istekleri tek kapıdan sayılarak/aralıklı geçsin, sayaç Firestore'da kalıcı olsun.

**Architecture:** `tomtom.cagir()` tüm TomTom HTTP çağrılarının tek kapısı (aralık, sayaç, 429 retry, tur bütçesi). `Sayac` opsiyonel bir depo (`FirestoreSayacDeposu`) ile kalıcı. Workflow ilk adımda bir sonraki çalışmayı kuyruğa atar.

**Tech Stack:** Python 3.12, requests, firebase-admin, GitHub Actions, pytest (yalnızca yerel venv).

**Spec:** `docs/superpowers/specs/2026-12-11-toplayici-guvenilirlik-design.md`

## Global Constraints
- İstekler arası en az `0.5` sn (tüm TomTom çağrıları)
- 429 tekrarları: en fazla 2; bekleme `Retry-After` (üst sınır 30 sn) yoksa 2, 5 sn
- Tur başına toplam bekleme bütçesi 60 sn
- Aynı gün 3. tur-bırakmada gün durdurulur
- Firestore: `trafik_sayac/{YYYY-MM-DD}` alanları `gunluk`, `birakilan`, `durdurulan`; `trafik_sayac/{YYYY-MM}` alanı `aylik`
- `http.istek` 429'da tekrar denemez (İZTEK kendi `LIMIT_TEKRAR`'ını kullanır)

## Review Focus
- Firestore erişilemezse sayaç yerel dosyaya düşmeli, toplama durmamalı → Task 1 testi `test_depo_hatasi_yerele_duser`
- `Retry-After` sayısal değilse (HTTP tarihi) varsayılan beklemeye düşmeli → Task 2 `test_retry_after_gecersiz`
- Gece çalışması hiç TomTom isteği atmamalı → Task 3 `test_gece_istek_yok`
- 429 sonrası kalan hatlar "limit" olarak işaretlenip tur kesilmeli → Task 3 `test_tur_limitte_kesilir`
- 401/403 hâlâ `AnahtarYok` → Task 2 `test_anahtar_reddi`

---

### Task 1: Kalıcı sayaç

**Files:** Modify `collector/tomtom.py` (Sayac), `collector/firestore.py`; Test `tests/test_sayac.py`

**Interfaces — Produces:**
- `Sayac(cfg: dict, depo=None)`; yeni `tur_birakildi() -> None` (birakilan += 1; ≥3 ise `bugun_durdur()`)
- `FirestoreSayacDeposu(db)`: `oku(gun: str, ay: str) -> dict` (`gunluk, aylik, birakilan, durdurulan`), `artir(gun, ay) -> None` (Increment), `yaz(gun: str, alanlar: dict) -> None` (merge)
- Depo çağrısı istisna atarsa uyarı loglanır, yerel dosyaya yazılır

- [ ] Test: sahte depo ile `artir` → depo.artir çağrılır, `durum()['gunluk']` artar; init'te depo değerleri yüklenir; `tur_birakildi` 3. kez `durdurulan_gun` set eder; `test_depo_hatasi_yerele_duser`
- [ ] Çalıştır, FAIL gör (`.venv/Scripts/python -m pytest tests/test_sayac.py -q`)
- [ ] Uygula
- [ ] PASS
- [ ] Commit

### Task 2: TomTom istek kapısı + http revert

**Files:** Modify `collector/http.py`, `collector/tomtom.py`, `collector/otobus.py:126-150`; Test `tests/test_kapi.py`

**Interfaces — Produces:**
- `http.LimitHatasi(mesaj, retry_after: float | None = None)`; `istek` 429'da hemen fırlatır, `Retry-After` sayıysa ekler
- `tomtom.tur_baslat(butce_sn: float = 60) -> None`
- `tomtom.cagir(sayac, method: str, url: str, **kw) -> requests.Response` — her deneme: aralık bekle → `izin_var_mi` (yoksa `KotaHatasi`) → `artir` → `istek`; 429'da bekle/tekrar; bütçe aşılırsa veya tekrarlar biterse `LimitHatasi`; 401/403 → `AnahtarYok`
- `_get` ve `otobus.sorgula` `cagir` kullanır; `_get` artık `bugun_durdur` çağırmaz; `otobus.tur`'daki `ISTEK_ARASI_SN` sleep'i kaldırılır

- [ ] Test (time.sleep ve istek monkeypatch): 429,429,200 → 3 artir, beklemeler [2,5]; `Retry-After: 7` → 7; `Retry-After: 99` → 30; `test_retry_after_gecersiz`; bütçe 5 sn iken 429 → LimitHatasi; iki çağrı arası ≥0.5 sn; `test_anahtar_reddi`
- [ ] FAIL → uygula → PASS
- [ ] Commit

### Task 3: Tur davranışı, gece, zincir

**Files:** Modify `bulut.py` (`tomtom_turu`, `main`), `collector/otobus.py` (`tur`), `.github/workflows/toplayici.yml`, `collector/firestore.py` (Yukleyici'den depo), `docs/veri_formati.md`; Test `tests/test_tur.py`

- `otobus.tur` ve `tomtom_turu`: `LimitHatasi` → o kayıt `hata: limit`, kalanlar `hata: limit`, `sayac.tur_birakildi()`, döngü biter. Her turdan önce `tomtom.tur_baslat()`
- `main`: `Sayac(cfg, FirestoreSayacDeposu(yukleyici.db))`; çalışma saati dışında `bitis`'e kadar uyuyup çıkar (istek yok)
- Workflow: `permissions: {actions: write, contents: read}`; checkout'tan önce adım `gh workflow run toplayici.yml --ref main` (`GH_TOKEN: ${{ github.token }}`, `continue-on-error: true`); cron yedek kalır
- Doküman: `trafik_sayac` koleksiyonu tabloya eklenir

- [ ] Test: `test_tur_limitte_kesilir` (2. hatta LimitHatasi → 1 başarılı + N-1 limit kaydı, tur_birakildi 1 kez); `test_gece_istek_yok` (calisma_saatinde False → cagir hiç çağrılmaz)
- [ ] FAIL → uygula → PASS
- [ ] Tüm testler + `python -c "import bulut"`
- [ ] Commit, push, elle 1 dispatch; ilk adımın sonraki çalışmayı kuyruğa attığını `gh run list` ile doğrula
