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
| `tomtom.jsonl` | `rota, su_an_sn, trafiksiz_sn, normal_sn, olayli_sn, gecikme_sn, mesafe_m, kalkis, varis, oran, seviye, ham` |
| `eshot_konum.jsonl` | `hat, otobusler[{otobus_id, enlem, boylam, yon}], ham` |
| `eshot_durak.jsonl` | `durak_id, otobusler[{otobus_id, hat, hat_adi, kalan_durak, yon, enlem, boylam, engelli, bisiklet}], ham, web[{hat, hat_adi, mesafe_m, kalan_sn, mesafe_metin, sure_metin}]`, varsa `web_hata` |

## Firestore (Firebase projesi: `yolbulan`)

Bulut toplayıcısı (`bulut.py`, GitHub Actions) Firestore'a yazar. Koleksiyon adları Yol Bul'unkilerle karışmasın diye `trafik_` ile başlar.

| Yol | İçerik |
|---|---|
| `trafik_gunler/{YYYY-MM-DD}` | Günlük özet; yukarıdaki özet JSON'la aynı format. Her turda güncellenir. |
| `trafik_gunler/{tarih}/tomtom/{HHMM}_{rota}` | Tek TomTom ölçümü (`tomtom.jsonl` satırıyla aynı) |
| `trafik_gunler/{tarih}/eshot_konum/{HHMM}` | `{ts, hatlar: {"285": {otobusler:[...]} veya {hata}}}` |
| `trafik_gunler/{tarih}/eshot_durak/{HHMM}` | `{ts, duraklar: {"41352": {otobusler:[...]} veya {hata}}}` |
| `trafik_statik/hatlar/liste/{hat}` | `hatlar_statik.json` içindeki hat; güzergah `guzergah_gidis` / `guzergah_donus` alanlarında **GeoPoint listesi** olarak (Firestore iç içe diziyi kabul etmiyor) |
| `trafik_statik/duraklar` | `{duraklar: [...]}` |
| `trafik_statik/meta` | `{hatlar, guncelleme}`; statik veri 7 günde bir yenilenir |

ESHOT "Otobüsüm Nerede" sayfası GitHub IP'lerini engellediği için bulut verisinde `web` alanı yoktur. Android uygulamasının okuyabilmesi için `firestore.rules` dosyasına `trafik_gunler` ve `trafik_statik` için okuma izni eklenmeli.
