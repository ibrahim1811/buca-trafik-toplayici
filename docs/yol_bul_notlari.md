# "Yol Bul" projesinden öğrenilenler

Kaynak: `C:\Users\Kayra\yolbul` (React Native / Expo). Özellikle `src/services/iztek/iztekService.ts` ve `src/services/iztek/eshotWebService.ts` incelendi. Aşağıdaki bilgiler 2026-12-10'da canlı istekle doğrulandı. Örnek yanıtlar `docs/ornek_yanitlar/` klasöründe.

## İZTEK açık API (anahtar gerekmez)

Kök adres: `https://openapi.izmir.bel.tr/api/iztek`

### `GET /hatotobuskonumlari/{hatNo}`: hattaki otobüslerin anlık konumu

```json
{"HataVarMi":false,"HataMesaj":"","HatOtobusKonumlari":[{"OtobusId":2014,"Yon":1,"KoorX":"38,39551333","KoorY":"27,19411667"}]}
```

- **`KoorX` enlem, `KoorY` boylam.** İsimleri yanıltıcı.
- Ondalık ayırıcı **virgül** olabilir. `","` karakterini `"."` ile değiştirip sayıya çevir.
- Aynı `OtobusId` birden fazla kez gelebilir, bazıları `"0","0"` koordinatlı olur. Koordinatı 0 olanları at; her `OtobusId` için ilk geçerli kaydı al.
- `Yon`: 0, 1 veya 2 gelebiliyor (gözlendi). Güzergah CSV'sindeki YON (1/2) ile birebir aynı olduğu doğrulanmadı.

### `GET /duragayaklasanotobusler/{durakId}`: durağa yaklaşan otobüsler

```json
[{"OtobusId":2140,"HatNumarasi":353,"HatAdi":"TINAZTEPE - GAZİEMİR","KalanDurakSayisi":1,"HattinYonu":2,"KoorX":"38,35386333","KoorY":"27,14693333","EngelliMi":false,"BisikletAparatliMi":false}]
```

- Konum ve kalan durak sayısını verir, **dakika vermez.**
- Yol Bul dakikayı `kalan durak × 1.5 dk × trafik çarpanı` formülüyle ya da güzergah boyunca mesafe ÷ 25 km/sa ile tahmin ediyor.

### `GET /hattinyaklasanotobusleri/{hatId}/{durakId}`

Denemede boş dizi döndü. Toplayıcıda kullanılmıyor.

### İstek limiti

Limit aşılınca İZTEK HTTP 429 ve `{"message":"API rate limit exceeded"}` döner. **Ölçülen limit: IP başına yaklaşık saniyede 1 istek.** Art arda 5 istekten 3'ü 429 aldı; 1,5 sn arayla atılan istekler hep geçti. Yol Bul limitte 60 sn bekliyor. Toplayıcı ise istekleri 1,3 sn arayla sıraya koyuyor, 429 gelirse 2 sn ve 4 sn bekleyip tekrar deniyor. Android uygulamasında da istekler aynı şekilde aralıklı atılmalı.

## ESHOT "Otobüsüm Nerede" sayfası (resmî kalan süre)

Yol Bul yaklaşan otobüsleri artık bu sayfadan alıyor. Durak QR kodlarının açtığı sayfa budur.

- `POST https://www.eshot.gov.tr/tr/OtobusumNerede/290`
- Form alanları: `hatId=` (boş), `durakId={id}`, `hatYon=1`
- **Güncel durum:** Sayfa artık `__RequestVerificationToken` (ASP.NET anti-forgery) istiyor. Önce GET ile sayfa açılır; aynı çerez oturumunda gizli alandaki token alınıp POST'a eklenir. Token olmadan istek 302 ile `/Hata.html`'e yönleniyor. **Yol Bul'daki `eshotWebService.ts` bu yüzden şu an büyük ihtimalle boş liste dönüyor.**
- Yanıt HTML. `table-responsive only-desktop` tablosunda 4 sütun var: `HAT`, `HAT ADI`, `DURAĞA MESAFE` ("357 metre"), `KALAN SÜRE` ("1 dk", "51 saniye", "durakta").
- **"51 saniye" gibi saniye değerleri var.** Yol Bul `parseInt` ile bunu 51 **dakika** okuyor; bu bir hata. Toplayıcı saniye ve dakikayı ayırıyor (`kalan_sn`).
- Konum ve otobüs ID'si vermez.

Toplayıcı ev durağı için iki kaynağı da kaydeder: İZTEK (konum, kalan durak, otobüs ID) ve ESHOT sayfası (resmî süre ve mesafe). İkisi `eshot_durak.jsonl`'da aynı satırdadır.

## Durak ID'leri

- GTFS `stop_id` = İZTEK durak ID'si = `eshot-otobus-duraklari.csv` içindeki `DURAK_ID`.
- Yol Bul, en yakın İZTEK durağını 200 m sınırıyla KD-ağacı kullanarak buluyor.
- ESHOT Mobil uygulaması gibi, ilk durakta kalkış bekleyen otobüsleri göstermiyor (`isWaitingAtTerminal`).

## Statik veri

- Yol Bul GTFS kullanıyor: `assets/gtfs/bus-eshot-gtfs` (routes, trips, stops, stop_times, shapes).
- **GTFS'te `284` hattı yok, açık veri CSV'sinde var.** Bu yüzden toplayıcı açık veri CSV'lerini kullanıyor.
- CSV'ler `;` ile ayrılmış, UTF-8 kodlu.
- Güzergah CSV'sinde sütun sırası `HAT_NO;YON;BOYLAM;ENLEM`; **boylam önce geliyor.**
- Durak CSV'sinde `DURAKTAN_GECEN_HATLAR` alanı `-` ile ayrılmış (`29-30`).

## Android uygulaması için öneriler

- Canlı otobüs: doğrudan İZTEK. Android 13 ve öncesinde `eshot.gov.tr` için Sectigo R46 kök sertifikası gerekiyor; Yol Bul bunu `network_security_config` ile ekliyor (`plugins/withEshotTrust.js`).
- ESHOT IP engeli yüzünden Cloudflare Worker üzerinden proxy çalışmıyor (Yol Bul notu).
