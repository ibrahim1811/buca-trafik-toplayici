# Veri formatı (sözleşme) — `sema_surumu: 1`

Android uygulaması bu dosyaları okur. **Alan adlarını değiştirme.** Bir değişiklik gerekiyorsa `sema_surumu` değerini artır ve eski alanları koru.

Tüm zamanlar `Europe/Istanbul` saat dilimindedir ve ISO 8601 formatında `+03:00` ile yazılır.

## Kalıcı ID'ler

| Tür | Örnek | Not |
|---|---|---|
| Rota | `ev_sirinyer`, `sirinyer_ev` | `config.json` → `rotalar[].id` |
| Hat | `"285"` | Her zaman string |
| Durak | `40036` | İZTEK / GTFS / açık veri `DURAK_ID` (sayı) |

## Doluluk seviyesi

`oran = su_an_sn / trafiksiz_sn` (TomTom: `travelTimeInSeconds / noTrafficTravelTimeInSeconds`)

| Koşul | `seviye` |
|---|---|
| oran < `esikler.orta` | `akici` |
| oran < `esikler.yogun` | `orta` |
| oran < `esikler.cok_yogun` | `yogun` |
| oran ≥ `esikler.cok_yogun` | `cok_yogun` |

Varsayılan eşikler: `orta` 1.15, `yogun` 1.40, `cok_yogun` 1.80. Kullanılan eşikler her özet JSON'unda `esikler` alanında yer alır. Hesap kodu: `collector/hesap.py`.

## Günlük özet: `data/export/ozet_YYYY-MM-DD.json`

```json
{
  "sema_surumu": 1,
  "tarih": "2026-12-11",
  "olusturma": "2026-12-12T00:05:01+03:00",
  "esikler": {"orta": 1.15, "yogun": 1.4, "cok_yogun": 1.8},
  "rotalar": {
    "ev_sirinyer": {
      "mesafe_m": 5400,
      "slotlar": [
        {"saat": "08:10", "su_an_dk": 21, "normal_dk": 15, "trafiksiz_dk": 12, "gecikme_dk": 9, "oran": 1.75, "seviye": "yogun"}
      ],
      "en_yogun": {"saat": "08:20", "su_an_dk": 24},
      "en_akici": {"saat": "06:00", "su_an_dk": 12}
    }
  },
  "hatlar": {
    "285": {"gozlem_sayisi": 1080, "basarili_sorgu": 1079, "hatali_sorgu": 1, "ortalama_aktif_otobus": 6.2}
  }
}
```

- `normal_dk`: TomTom'un o saat için tarihsel ortalaması (`historicTrafficTravelTimeInSeconds`). "Normalde X dk" olarak gösterilir.
- `slotlar` yalnızca başarılı sorguları içerir. Hatalı sorgular ham veride `hata` alanıyla durur.
- `gozlem_sayisi`: Gün boyunca görülen otobüs konumu sayısı. `ortalama_aktif_otobus`: Bir sorgudaki ortalama otobüs sayısı.

## Otobüs hattı süreleri (`hat_sureleri`)

Kullanıcıya ESHOT canlı verisi gösterilmez (`eshot_canli: false`); konumlar yalnızca kalibrasyon için toplanır. Her hat ve yön için (`{hat}_{gidis|donus}`, ör. `104_gidis`) hattın açık veri güzergahı TomTom'a `supportingPoints` olarak verilir. TomTom **otobüs modunda** o yolu birebir takip eder. Varsayılan sıklık 15 dakikadır (`otobus_aralik_dk`).

**Algoritma** (`collector/otobus.py`):

```
otobus_sn = yol_sn + durak_sayisi × 26 sn × durma_olasiligi(saat)
durma_olasiligi: 07:00–09:30 ve 17:00–19:30 → 0,85 · 06:00–21:00 arası diğer saatler → 0,65 · gece → 0,45 · hafta sonu ×0,85
```

- `yol_sn`: TomTom'un güzergah üzerindeki süresi; anlık, trafiksiz ve tarihsel ("normalde") olarak ayrı ayrı alınır.
- `durak_sayisi`: Güzergaha 35 m'den yakın duraklar. Karşılıklı aynı isimli duraklar tek sayılır.
- **Ev durağı:** `ev_duraklari` listesindeki bir durak güzergahtaysa o kullanılır, değilse eve en yakın durak (en fazla 800 m) seçilir. TomTom'un rota ilerleme bilgisiyle (`progress`) durağa kadar ve duraktan sonraki süre ayrılır.

### Durak süreleri (`duraklar`)
Her `hat_sure` kaydında hattın durakları sırayla: `{id, ad, m, enlem, boylam, su_an, normal, trafiksiz}`. `m` hat başından metre, süreler hat başından o durağa birikimli saniye (kalibrasyon ve durak kaybı dahil). İki durak arası süre = `inis.su_an − binis.su_an`; `otobus.durak_arasi(kayit, binis, inis)` ve `python sure.py <hat> <binis> <inis>` bunu hesaplar.

### Aktarma
`collector/aktarma.py` → `secenekler(kayitlar, binis, inis)`: `trafik_son` kayıtlarından doğrudan ve tek aktarmalı yollar. Aktarma = iki farklı hattın en fazla 250 m arayla iki durağı; süre = 1. bacak + yürüme (1,2 m/sn) + bekleme + 2. bacak. Bekleme varsayılan 600 sn; `canli_uygula` ESHOT `duragayaklasanotobusler` ile varıştan sonraki ilk otobüse göre hesaplar. Ad eşleşmesinde tam ad varsa o, yoksa içeren duraklar alınır. CLI: `python aktarma.py <binis> <inis> [--canli] [--yurume 250]`.

### Kalibrasyon (ESHOT ile otomatik)

TomTom bazı yerlerde sıkışıklığı az gösteriyor. Örneğin 875 dönüşünde 19:00'da Şirinyer → Buca Vergi Dairesi için model 7 dk diyor, gözlenen süre 10–12 dk. Bu yüzden tahmin gerçek otobüs hareketine göre düzeltilir:

1. Bulut, ESHOT/İZTEK otobüs konumlarını dakikada bir kaydeder (`kalibrasyon_topla: true`). Bu veri yalnızca ölçüm içindir.
2. Her hat-yön güzergahı yaklaşık 2 km'lik **bölümlere** ayrılır (`bolum_sinirlari`). İlk sınır 50 m'dedir, böylece kalkış anı yakalanır.
3. `kalibre.py` her gece (TR 00:20) bir önceki günün verisini işler:
   - Her otobüsün konumları güzergaha izdüşürülür ve güzergah boyunca ileri giden seferler ayrılır.
   - Bölüm sınırlarından geçiş zamanları ara değerlemeyle bulunur.
   - Gerçek süre, aynı saatteki model süresine (`hat_sure` kaydındaki `bolumler`) bölünür ve bir oran elde edilir.
4. Oranlar kovalara toplanır: `hi_HH` (hafta içi, saat) / `hs_HH` (hafta sonu) × bölüm. Günlük medyan, ağırlıklı ortalamayla birleştirilir (geçmiş en fazla 40, yeni gün en fazla 10 ağırlık).
5. Tahmin yapılırken her bölümün çarpanı şu sırayla aranır: aynı kova → aynı saat diğer gün tipi → ±1 saat → `genel`. En az 3 ölçüm olmalı, yoksa çarpan 1.

Kayıtta `otobus` kalibre edilmiş, `otobus_ham` düzeltilmemiş süredir. `kalibrasyon.carpan` toplam düzeltme oranını gösterir.

Firestore: `trafik_kalibrasyon/{hat}_{yon}` = `{bolum_sinirlari, kovalar: {"hi_19": {"0": {"f": 1.48, "n": 23}}, "genel": {...}}, guncelleme}`

Özet içinde:

```json
"hat_sureleri": {
  "104_gidis": {
    "hat": "104", "yon": "gidis", "ad": "BUCA TOPLU KONUTLARI → KONAK", "mesafe_m": 19063, "durak_sayisi": 58,
    "ev_duragi": {"durak_id": 41352, "ad": "Kolej", "yuruyus_m": 182},
    "slotlar": [{"saat": "08:15", "otobus_dk": 72, "otobus_normal_dk": 66, "otobus_trafiksiz_dk": 62, "yol_dk": 58,
                 "oran": 1.18, "seviye": "orta", "ev_kadar_dk": 16, "ev_sonra_dk": 54}],
    "en_yogun": {"saat": "08:15", "otobus_dk": 72}, "en_akici": {"saat": "06:00", "otobus_dk": 58}
  }
}
```

- `ev_sonra_dk`: Ev durağından binince hattın sonuna kadar geçen süre (gidişte "evden şehre").
- `ev_kadar_dk`: Hattın başından ev durağına kadar geçen süre (dönüşte "şehirden eve").

## Statik hat verisi: `data/export/hatlar_statik.json`

```json
{
  "sema_surumu": 1,
  "hatlar": {
    "285": {
      "hat_no": "285", "ad": "EVKA 1 - KONAK", "baslangic": "EVKA 1", "bitis": "KONAK",
      "guzergah": {"gidis": [[38.39, 27.19]], "donus": [[38.41, 27.13]]},
      "durak_idleri": [40036]
    }
  },
  "duraklar": [
    {"durak_id": 40036, "ad": "Dokuz Eylül Eğitim Fakültesi", "enlem": 38.3856, "boylam": 27.1704, "hatlar": ["104"]}
  ]
}
```

Koordinatlar `[enlem, boylam]` sırasıyla yazılır. Güzergahta `gidis` = YON 1, `donus` = YON 2.

## Rota geometrisi: `data/geometri/{rota}_{tarih}.json`

`{"sema_surumu":1,"rota":"ev_sirinyer","tarih":"2026-12-11","noktalar":[[enlem,boylam],...]}`. Her rota için günde bir kez yazılır.

## Ham veri: `data/raw/YYYY-MM-DD/*.jsonl`

Ham veri asla değiştirilmez. Her satır bağımsız bir JSON nesnesidir ve `ts` alanı zorunludur. Başarısız sorgu da yazılır: `{"ts":..., "rota"|"hat"|"durak_id":..., "hata":"timeout"|"baglanti_yok"|"limit"|...}`

| Dosya | Satır alanları |
|---|---|
| `tomtom_hat.jsonl` | `hat, yon, id, ad, mesafe_m, durak_sayisi, durma_olasiligi, yol{su_an_sn, trafiksiz_sn, normal_sn, gecikme_sn}, otobus{su_an_sn, trafiksiz_sn, normal_sn}, otobus_ham{...}, kalibrasyon{bolum, kalibre_bolum, carpan}, bolumler[{bolum, bas_m, bit_m, yol_sn, durak, f, n}], oran, seviye, ev_duragi{durak_id, ad, yuruyus_m, kadar_durak, kadar_su_an_sn, kadar_normal_sn, sonra_durak, sonra_su_an_sn, sonra_normal_sn}, ham` |
| `tomtom.jsonl` | `rota, su_an_sn, trafiksiz_sn, normal_sn, olayli_sn, gecikme_sn, mesafe_m, kalkis, varis, oran, seviye, ham` |
| `eshot_konum.jsonl` | `hat, otobusler[{otobus_id, enlem, boylam, yon}], ham` |
| `eshot_durak.jsonl` | `durak_id, otobusler[{otobus_id, hat, hat_adi, kalan_durak, yon, enlem, boylam, engelli, bisiklet}], ham, web[{hat, hat_adi, mesafe_m, kalan_sn, mesafe_metin, sure_metin}]`, varsa `web_hata` |

## Firestore (Firebase projesi: `yolbulan`)

Bulut toplayıcısı (`bulut.py`, GitHub Actions) Firestore'a yazar. Koleksiyon adları Yol Bul'unkilerle karışmasın diye `trafik_` ile başlar.

| Yol | İçerik |
|---|---|
| `trafik_gunler/{YYYY-MM-DD}` | Günlük özet; yukarıdaki özet JSON'la aynı format. Her turda güncellenir. |
| `trafik_gunler/{tarih}/tomtom/{HHMM}_{rota}` | Tek TomTom ölçümü (`tomtom.jsonl` satırıyla aynı) |
| `trafik_gunler/{tarih}/hat_sure/{HHMM}_{hat}_{yon}` | Tek hat süresi ölçümü (`tomtom_hat.jsonl` satırıyla aynı) |
| `trafik_gunler/{tarih}/eshot_konum/{HHMM}` | `{ts, hatlar: {"285": {otobusler:[...]} veya {hata}}}` |
| `trafik_gunler/{tarih}/eshot_durak/{HHMM}` | `{ts, duraklar: {"41352": {otobusler:[...]} veya {hata}}}` (yalnızca `eshot_canli: true` iken) |
| `trafik_statik/hatlar/liste/{hat}` | `hatlar_statik.json` içindeki hat; güzergah `guzergah_gidis` / `guzergah_donus` alanlarında **GeoPoint listesi** olarak (Firestore iç içe diziyi kabul etmiyor) |
| `trafik_statik/duraklar` | `{duraklar: [...]}` |
| `trafik_kalibrasyon/{hat}_{yon}` | Bölüm × saat dilimi kalibrasyon çarpanları |
| `trafik_son/{hat}_{yon}` | O hat-yönün en son `hat_sure` kaydı (tek okumayla güncel durum) |
| `trafik_yollar/{rota}` | `{yollar: {yol_id: ["i:j" hücreler]}}` — araba alternatif yollarının kimliği |
| `trafik_kova/araba_{rota}_{yol_id}` | `{rota, yol_id, etiket, mesafe_m, degerler: {gun: {"HH:MM": [sn ≤8]}}}` |
| `trafik_kova/hat_{hat}_{yon}` | `{hat, yon, ad, duraklar, degerler: {gun: {dilim: [toplam_sn]}}, sekil: {gun: {dilim: [0..1]}}}` |
| `trafik_aralik/{hat}_{yon}` | `{kovalar: {"hi_08": [sefer aralığı sn ≤30]}}` — bekleme = medyan/2 |
| `trafik_profil/araba_{rota}_{gun}_{HH}` | TomTom ileri tarihli: `{alternatifler: [{ts, yol_id, etiket, su_an_sn, mesafe_m}]}` |
| `trafik_profil/hat_{hat}_{yon}_{gun}_{HH}` | `{hat, yon, ad, ts, duraklar: [{id, ad, su_an}]}` |
| `trafik_oneri/{hedef}_{yon}_{gun}` | Uygulamanın okuduğu öneri belgesi (aşağıda) |
| `trafik_sayac/{YYYY-MM-DD}` | `{gunluk, birakilan, durdurulan}` — gerçek gönderilen TomTom istekleri; 3. tur bırakmada `durdurulan: true` |
| `trafik_sayac/{YYYY-MM}` | `{aylik}` |
| `trafik_statik/meta` | `{hatlar, guncelleme}`; statik veri 7 günde bir yenilenir |

ESHOT "Otobüsüm Nerede" sayfası GitHub IP'lerini engellediği için bulut verisinde `web` alanı yoktur. Android uygulamasının okuyabilmesi için `firestore.rules` dosyasına `trafik_gunler` ve `trafik_statik` için okuma izni eklenmeli.

## Öneriler (`trafik_oneri/{hedef}_{yon}_{gun}`)
`hedef`: sirinyer, radikal, hasanaga, tinaztepe, evka1_pazar · `yon`: `git` (ev→hedef) / `don` (hedef→ev) · `gun`: 1 (Pzt)–7 (Paz).
```
{hedef, yon, gun, guncelleme, sema_surumu: 1,
 kovalar: {"08:00": {araba: [{yol_id, etiket, sure_sn, p80_sn, mesafe_m, kaynak, n}],
                     otobus: [{bacaklar: [{hat, yon, binis:{id,ad}, inis:{id,ad}, sure_sn}], bekleme_sn, yurume_m, sure_sn, kaynak, n}]}},
 en_iyi: {araba: [{saat, sure_sn, yol_id, etiket}], otobus: [{saat, sure_sn, ozet}]}}
```
Kova 30 dk. `kaynak: "olcum"` = o gün×dilimde ≥3 kendi ölçümün medyanı; `"profil"` = TomTom ileri tarihli tahmin × öğrenilmiş oran. Otobüs `sure_sn` kapıdan kapıya (yürüme 1,2 m/sn × 1,3 + beklemeler + yolculuk). Gece `oneri.yml` (toplayıcı zinciri 00 saatinde tetikler) üretir. Profil sorguları TomTom bütçesi için bölünür: her gece saatlerin üçte biri sorulur, bir gün×saat profili 3 haftada bir yenilenir.

## Şehir geneli trafik (karo) — 2026-12

### GitHub Releases (ham arşiv, Firebase'e yazılmaz)
| Release | İçerik |
|---|---|
| `karo-hucreler` | `hucreler.npz` (hücre kaydı: `xy` [karo_x, karo_y, hx, hy], `enlem`, `boylam`, `tip` kodu, `tipler`; yalnız büyür), `bos.json` (yolsuz karolar), `serbest.npz` (hücre serbest hızı p90, son işlenen `tarih`) |
| `karo-YYYY-MM-DD` | Her toplayıcı çalışmasının `HHMM.npz` dosyası; anahtar `tHHMM` → uint8 hız dizisi (hücre sırasıyla; 255 veri yok, 254 kapalı yol; kısa diziler sonu 255 ile doldurulur) |
| `ag-v1` | `ag.npz` — OSM araç yol ağı (düğüm, kenar, uzunluk, maxspeed, sınıf, ad, tek yön, eşleme noktaları) |
| `hiz-guncel` | `tablo.npz` (`tablo[kenar, gün 0-6, dilim 0-35]` uint8 km/s, 06:00'dan 30 dk; `tarihler`), `katsayi.npz` (8 yol sınıfı için TomTom/motor süre katsayısı) |
| `eshot-YYYY-MM-DD` | Tüm hatların konumları `HHMM.json.gz`: `[{bas, hatlar: {hat: {t, o: [[otobus_id, enlem, boylam, yon]]}}}]` |
| `hat-guncel` | `hatlar.json.gz` — tüm hat-yön tabloları (aşağıdaki `trafik_hat` belgelerinin hepsi) |

### Firestore
| Koleksiyon | İçerik |
|---|---|
| `trafik_ilce/{YYYY-MM-DD}` | `{tarih, guncelleme, ilceler: {Buca: {"08:15": {hiz, oran, n}}}}` — `oran` = ortalama hız / serbest hız (1 = akıcı) |
| `trafik_hiz/{gun}_{parca}` | Gün (1=Pzt) için hız tablosu, zlib sıkıştırılmış `veri` (kenar × 36 uint8), `parca`/`toplam`, `kenar_sayisi`, `ag: "ag-v1"` |
| `trafik_hat/{hat}_{yon}` | `{hat, yon, ad, duraklar: [{id, ad, m, enlem, boylam}], aralik: {"hi_08": sn}, bolum: {"hi_08": [durak arası sn | null]}, tarihler}` (`hi` hafta içi, `hs` hafta sonu) |
| `trafik_sayac/{gün}` | `karo` alanı: o günkü karo isteği sayısı (sınır 45.000) |

### Komut
`python nasil.py <nereden> <nereye> [--tarih] [--saat] [--cikis] [--otobus]` — yer: `ev`, yer kimliği (`sirinyer`…), `enlem,boylam` ya da adres (TomTom arama).
