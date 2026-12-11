# Toplayıcı güvenilirliği — tasarım (küçük değişiklik)

## Amaç
Bulut toplayıcı 06:00–24:00 arası kesintisiz veri toplasın, TomTom ücretsiz kotası (2.500/gün) aşılmasın. Veri Yol Bul tahminleri ve gerçek yolculuk karşılaştırması için kullanılıyor; boşluklar modeli zayıflatır.

## Hedefler
- GitHub cron'a bağımlı olmadan zincirleme çalışma
- Gerçek gönderilen her TomTom isteği sayılsın, sayaç runner'lar arası kalıcı olsun
- QPS kaynaklı 429'lar veri kaybettirmesin
- İZTEK istekleri eski davranışına dönsün (çift retry yok)

## Hedef olmayanlar
- Kalibrasyon/model mantığında değişiklik, yeni hat ekleme, Android tarafı

## Yaklaşımlar
1. **Kendini zincirleyen çalışma (seçilen)** — dış servis yok; zincir koparsa cron yedek.
2. Dış zamanlayıcı (cron-job.org) — en güvenilir ama dışarıda GitHub token gerekir.
3. Sadece GitHub cron — en basit, bugün hiç tetiklenmedi, gecikme/atlama riski yüksek.

## Tasarım
**Zincir** (`toplayici.yml`): job başında `gh workflow run toplayici.yml` ile bir sonrakini kuyruğa atar (`permissions: actions: write`, `GITHUB_TOKEN`). Başta atıldığı için çalışma çökse de zincir sürer. `concurrency` grubu tek bekleyen çalışmaya izin verdiği için cron + zincir çakışması kopya üretmez. Zincir 7/24 döner; çalışma saati dışındaki çalışma API çağırmadan blok sonuna kadar bekler (public repo → Actions dakikası ücretsiz). Cron yedek olarak kalır.

**Kalıcı sayaç**: `Sayac` Firestore `trafik_sayac/{YYYY-MM-DD}` belgesini `Increment` ile günceller (gunluk, durdurulan); ay toplamı `trafik_sayac/{YYYY-MM}`. Yerel dosya yalnızca Firestore yoksa yedek.

**TomTom istek kapısı** (`tomtom.py` içinde tek fonksiyon; `_get` ve `otobus.sorgula` bunu kullanır):
- Her gerçek deneme öncesi `izin_var_mi` + `artir`
- İstekler arası en az 0,5 sn (tüm TomTom çağrıları ortak, `tomtom_turu` dahil)
- 429'da `Retry-After` (üst sınır 30 sn) yoksa 2/5 sn bekle, en fazla 2 tekrar
- Tekrarlardan sonra hâlâ 429 → o turu bırak (`LimitHatasi` `tur`'da `break`), günü durdurma; aynı gün 3. tur-bırakma olursa günü durdur
- Tur başına toplam bekleme bütçesi 60 sn; aşılırsa tur kesilir

**http.istek**: 429 retry kaldırılır (eski davranış: hemen `LimitHatasi`); İZTEK kendi `LIMIT_TEKRAR` mantığıyla devam eder.

## Kısıtlar
- Günlük beklenen ~1.100 istek; `tomtom_gunluk_limit` 2000 kalır
- Job `timeout-minutes: 45`, blok 30 dk

## Builder'a kalan
- Firestore sayaç belge alan adları, testlerin biçimi
