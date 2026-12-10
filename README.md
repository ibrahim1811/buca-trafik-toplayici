# Buca Trafik Toplayıcı

Windows'ta çalışan bir veri toplayıcı. Topladığı veriler:

- **TomTom:** Ev ↔ Şirinyer rotası için arabayla "şu an" ve "normalde" kaç dakika sürdüğü, gecikme ve doluluk seviyesi. Varsayılan sıklık 10 dakikada bir.
- **ESHOT / İZTEK:** 875, 285, 284, 866 ve 104 numaralı hatlardaki otobüslerin anlık konumu ve ev durağına yaklaşan otobüsler. Varsayılan sıklık dakikada bir.

Veriler `data/` klasörüne yazılır. Android uygulamasının okuyacağı format `docs/veri_formati.md` dosyasında anlatılıyor.

## Kurulum

Python 3.11 veya üstü gerekir.

```powershell
cd C:\Users\Kayra\buca-trafik-toplayici
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### TomTom API anahtarı

1. https://developer.tomtom.com adresinden ücretsiz hesap aç. Kredi kartı gerekmez.
2. Dashboard → **Keys** bölümünden bir anahtar oluştur. Routing ve Search API'leri açık olmalı.
3. Anahtarı iki yoldan biriyle gir:
   - `.env.example` dosyasını `.env` adıyla kopyala ve `TOMTOM_API_KEY=...` satırını doldur.
   - Ya da uygulamada **Ayarlar** sekmesindeki "API anahtarı" alanına yapıştırıp **Kaydet**'e bas.
4. Ücretsiz kotanın günlük mü aylık mı olduğunu TomTom panelinden kontrol et ve Ayarlar'daki limitleri buna göre ayarla. Varsayılan kullanım: 2 rota × 6 sorgu/saat × 18 saat = günde 216 istek.

## Çalıştırma

```powershell
.venv\Scripts\python main.py
```

İlk açılışta:

1. **Ayarlar** sekmesine geç, TomTom anahtarını gir, ardından Ev ve Şirinyer için **Koordinatı bul**'a bas. Koordinatı elle de girebilirsin; elle girilen değer her zaman önceliklidir.
2. **Eve en yakın durakları bul**'a bas, ev durağını (veya durakları) işaretle ve **Kaydet**'e bas.
3. **Ana ekran**'a dön ve **▶ Başlat**'a bas.

Başlat'a basınca ilk TomTom sorgusu hemen atılır. Sonraki sorgular saatin tam dakikalarına hizalanır: TomTom 06:00, 06:10, 06:20…; ESHOT her dakika başı. 06:00'dan önce ve 24:00'ten sonra istek atılmaz (🌙 Gece modu). Uygulama açık kaldığı sürece her gece 00:05'te bir önceki günün özeti `data/export/ozet_YYYY-MM-DD.json` dosyasına yazılır. **Bugünü dışa aktar** düğmesi aynı özeti istendiği anda üretir.

## Klasörler

| Klasör | İçerik |
|---|---|
| `data/raw/YYYY-MM-DD/` | Ham JSONL. Asla silinmez veya değiştirilmez. |
| `data/export/` | Günlük özetler ve `hatlar_statik.json` (5 hattın güzergahı ve durakları) |
| `data/geometri/` | Rota çizgisi, günde bir kez yazılır |
| `data/sayac.json` | TomTom istek sayaçları |
| `static/` | İzmir Açık Veri CSV'leri, haftada bir yenilenir |
| `logs/toplayici.log` | 5 MB × 3 dosya döngülü log |

## Tek dosya `.exe` (isteğe bağlı)

```powershell
pip install pyinstaller
pyinstaller --onefile --windowed --name BucaTrafikToplayici --collect-data customtkinter main.py
```

`dist\BucaTrafikToplayici.exe` dosyasını istediğin klasöre koy. `config.json`, `.env`, `data/` ve `logs/` `.exe` ile aynı klasörde oluşur.

## Kaynak ve lisans

- Otobüs verisi: [İzmir Büyükşehir Belediyesi Açık Veri Portalı](https://acikveri.bizizmir.com), **CC BY 4.0**. ESHOT ve İZTEK API'leri.
- Yol süresi: [TomTom Routing API](https://developer.tomtom.com).
