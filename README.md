# Buca Trafik Toplayıcı

İzmir Buca için trafik ve otobüs süresi verisi toplayan bulut işi. GitHub Actions üzerinde TR saatiyle 06:00–24:00 arasında çalışır ve verileri Firebase **yolbulan** projesindeki Firestore'a yazar. Bu veriler, yazılacak Android uygulamasının veri kaynağı olacak.

## Ne topluyor?

- **Araç rotaları:** Ev ↔ Şirinyer rotası için "şu an" ve "normalde" kaç dakika sürdüğü, gecikme ve doluluk seviyesi. TomTom'dan 10 dakikada bir alınır.
- **Otobüs hatları:** 875, 285, 284, 866, 104 ve 465 numaralı hatların her iki yönü için tahmini otobüs süresi. Ev durağından binince ve ev durağına kadar geçen süre ayrıca hesaplanır. 15 dakikada bir güncellenir. TomTom, hattın gerçek güzergahını takip eder; üstüne durak kaybı eklenir.
- **Kalibrasyon:** ESHOT otobüs konumları dakikada bir yalnızca ölçüm için kaydedilir. `kalibre.py` her gece otobüslerin gerçek bölüm sürelerini TomTom tahminiyle karşılaştırır ve hat, bölüm ve saat bazında düzeltme çarpanı öğrenir.

Algoritma ve veri formatı `docs/veri_formati.md` dosyasında anlatılıyor. Yol Bul projesinden çıkarılan API notları `docs/yol_bul_notlari.md` dosyasında.

## Nasıl çalışıyor?

- `.github/workflows/toplayici.yml` her 10 dakikada bir tetiklenir. Aynı anda tek çalışma olur: biri bitince sıradaki başlar ve `bulut.py` 30 dakikalık bir bloğu toplar.
- `.github/workflows/kalibre.yml` her gece TR 00:20'de bir önceki günün kalibrasyonunu yapar.
- `.github/workflows/canli-tut.yml` ayda bir çalışır ve GitHub'ın 60 gün commit olmayan repoda zamanlamayı kapatmasını önler.
- Elle çalıştırmak için: Actions → **toplayici** → Run workflow.

### GitHub Secrets

| Secret | İçerik |
|---|---|
| `TOMTOM_API_KEY` | TomTom anahtarı (Routing + Geocoding API açık olmalı) |
| `FIREBASE_KEY_JSON` | Firebase servis hesabı JSON'unun tamamı |
| `TOPLAYICI_CONFIG` | `konumlar`, `rotalar`, `hatlar`, `ev_duraklari` içeren JSON. Ev bilgisi repoda yer almaz. |

Varsayılan ayarlar `collector/config.py` → `VARSAYILAN` içinde. `TOPLAYICI_CONFIG` bunların üzerine yazılır.

### TomTom kullanımı

Günde yaklaşık 1080 istek: 2 araç rotası × 6/saat + 12 hat-yön × 4/saat, 18 saat boyunca.

## Yerelde deneme

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
# .env → TOMTOM_API_KEY=..., firebase-key.json → servis hesabı
.venv\Scripts\python bulut.py --blok-dk 2
```

## Kaynak ve lisans

- Otobüs güzergahı ve durak verisi: [İzmir Büyükşehir Belediyesi Açık Veri Portalı](https://acikveri.bizizmir.com), **CC BY 4.0**.
- Yol süresi: [TomTom Routing API](https://developer.tomtom.com).
