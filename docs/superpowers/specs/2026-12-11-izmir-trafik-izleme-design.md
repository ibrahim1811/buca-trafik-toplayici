# İzmir trafik izleme sistemi — tasarım (proje, 4 aşama)

## Amaç
Kayra'nın kişisel kullanımı: İzmir'de herhangi bir A→B için "ne zaman çıkayım, arabayla hangi yol, otobüsle hangi hat" cevabı ve "şu an hangi yollar tıkalı" bilgisi. Veriler yalnızca Kayra'nın kendi kullanımı içindir.

## Kısıtlar
- TomTom ücretsiz: karo 50.000/gün (bizim sınır 45.000), rota/adres 2.500/gün (mevcut kullanım ~1.800 — dokunulmaz)
- Firebase ücretsiz: 20.000 yazma/gün, 50.000 okuma/gün, 1 GB. Ham veri Firebase'e **yazılmaz**; yalnızca gece özet/tablolar.
- Ham arşiv: GitHub Releases (repo geçmişi şişmez)
- Çalışma ortamı: GitHub Actions (public repo, dakika ücretsiz); job ≤ 6 saat
- Lisans notu: TomTom verisinin saklanması şartlarla kısıtlı olabilir; Kayra kişisel kullanım olarak kabul etti.

## Karo verisi (keşif sonucu)
`/traffic/map/4/tile/flow/absolute/{z}/{x}/{y}.pbf` → katman `Traffic flow`, MultiLineString, `traffic_level` = hız km/s, `road_type`, `road_closure`. z13'te ara sokaklar dahil. Extent 4096.

## Alan
bbox enlem 38.05–38.75, boylam 26.70–27.55 (Aliağa–Menemen–Kemalpaşa–Torbalı–Seferihisar–Urla), z13 ≈ 420 karo; ilk taramada yol içermeyen karolar `data/karo/bos.json`'a yazılıp atlanır.

## A. Karo toplama + arşiv
- `bulut.py` döngüsüne 15 dk karo turu (06–24), 8 paralel indirme, ayrı karo sayacı (`trafik_sayac` `karo` alanı, 45.000 sınır).
- **Hücre:** her MultiLineString z13 piksel koordinatında ~32 px (≈30 m) aralıkla örneklenir; anahtar `(x, y, px//32, py//32)` → kalıcı hücre kaydı (`hucreler.json`: anahtar → indeks, merkez enlem/boylam, road_type), yalnızca sona ekleme.
- **Anlık görüntü:** uint8 hız dizisi (hücre indeksi sırasıyla; 255 = veri yok, 254 = kapalı yol).
- **Arşiv:** her Actions çalışması kendi görüntülerini `karo-YYYY-MM-DD` release'ine `HHMM.npz` (sıkıştırılmış) olarak yükler; hücre kaydı `karo-hucreler` release'inde güncel tutulur.
- **İlçe özeti (gece):** ilçe = sabit bbox listesi (Konak, Karşıyaka, Bornova, Buca, Bayraklı, Çiğli, Karabağlar, Gaziemir, Balçova, Narlıdere, Güzelbahçe, Menemen, Torbalı, Kemalpaşa). Hücre "serbest hız" = gözlenen hızların 90. yüzdeliği (hücre başına kayan). Özet: 15 dk × ilçe → ortalama hız ve oran. Firebase `trafik_ilce/{tarih}` (günde 1 belge).

## B. Yol ağı + hız tabloları
- OSM araç yol ağı (Overpass, `highway` ∈ motorway…residential, living_street; tek yön dahil) → düğüm/kenar; kenar = (u, v, uzunluk_m, maxspeed tahmini, road sınıfı, geometri). Sıkıştırılmış `ag.npz` → release `ag-v1` (yılda bir/elle yenilenir).
- Hücre→kenar eşlemesi: hücre merkezi en yakın kenara ≤ 20 m (ızgara indeksi); eşleme release'te önbellek.
- **Hız tablosu (gece):** dünün görüntülerinden her kenar × (gün, 30 dk) → medyan hız; kayan ortalama (ağırlık 1/4) uint8. Tam tablo `hiz_tablosu.npz` → release `hiz-guncel`; Firebase `trafik_hiz/{bolge}_{gun}` blob (bölge = 8 parça, belge < 1 MB), yalnızca o günün güncellenen bölümü yazılır.
- Veri yoksa kenar hızı = OSM maxspeed × sınıf katsayısı.

## C. Rota motoru
- `collector/yonlendirme.py`: zaman bağımlı A* (kenar süresi = uzunluk / o anki kova hızı; kova geçişinde güncellenir). En hızlı + en kısa + en az gecikmeli (serbest hıza oranla) üç rota; her biri yol adları ve süreyle.
- "Ne zaman çıkayım": verilen gün için 06:00–23:30 arası 30 dk'da bir hesap, en iyi 3 pencere.
- Kalibrasyon: mevcut TomTom rota ölçümleri (sabit yerler) ile motor süreleri karşılaştırılır, sınıf başına düzeltme katsayısı (gece).
- CLI `nasil.py <nereden> <nereye> [--gun] [--saat] [--otobus]`; yer = "enlem,boylam" veya TomTom adres araması (2.500 kotasından, nadir).
- Dışa aktarım: `ag.npz` + `hiz_tablosu.npz` Yol Bul'un ileride cihazda kullanması için (2. parça).

## D. Şehir geneli otobüs
- ESHOT statik: tüm hatların güzergah + durak sırası (mevcut CSV'ler).
- Ayrı workflow zinciri `eshot-genel`: 06–24 arası tüm hatların İZTEK konumu (1,3 sn aralık → ~8 dk/tur), tur bitince tekrar; ham → release `eshot-YYYY-MM-DD`.
- Gece: hat-yön başına sefer aralığı (mevcut `aralik` mantığı) ve durak-arası süreler (mevcut `kalibrasyon.seferler/gecis_zamani`) → hat × (gün tipi, saat) tablosu → Firebase `trafik_hat/{hat}_{yon}` (hat başına 1 belge) + release.
- Otobüs rotası: durak düğümleri + hat kenarları (öğrenilmiş süre) + aktarma kenarları (≤ 250 m yürüme + bekleme = aralık/2) + başlangıç/bitiş yürüme (≤ 600 m). En fazla 2 aktarma. `nasil.py --otobus`.

## Hedef olmayanlar
Yol Bul ekranları (ayrı iş), sesli navigasyon, İzmir metropol dışı ilçeler, metro/İZBAN/vapur (ilk sürümde yok).

## Yaklaşımlar
1. **Seçilen:** sıkıştırılmış anlık kayıt (Releases) + gece tabloları (Firebase).
2. Yalnız gece özeti — yeniden hesap yok.
3. Ham arşiv Firebase'de — kota dışı.

## Builder'a kalan
Overpass sorgu biçimi, A* sezgiseli, dosya bölünmesi, test biçimi, release yükleme aracı (`gh release upload`).
