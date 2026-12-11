# Gün/saat bazlı yolculuk önerileri — tasarım (proje)

## Amaç ve neden
Kayra ehliyet alıyor; bu sistem kişisel bir "ne zaman, hangi yoldan/hangi otobüsle" asistanı olacak. Yol Bul uygulamasında "şuraya gideceğim" dediğinde (evden çıkmadan önce veya yoldayken) gün ve saate göre öneri görecek: hangi saatte çıkarsa daha az trafik, arabayla hangi yol, otobüsle hangi hat/aktarma.

Bu doküman **1. parçayı** kapsar: toplayıcının genişletilmesi + gece öneri üretimi + Firestore sözleşmesi. Yol Bul ekranı (2. parça) ayrı tasarlanacak; yalnızca buradaki sözleşmeyi okur.

## Hedefler
- Sabit yerler için araba (alternatif yollarıyla) ve otobüs sürelerini düzenli ölçmek
- İlk günden öneri: TomTom geçmiş trafik profili (ileri tarihli `departAt`)
- Kendi ölçümü biriktikçe o gün×saat dilimi için kendi verisine geçmek
- Otobüs bekleme süresini ESHOT izlerinden öğrenilen sefer aralığından tahmin etmek
- Uygulamanın tek okumayla kullanabileceği öneri belgeleri

## Hedef olmayanlar
- Sesli/adım adım navigasyon, harita çizimi, Yol Bul ekranı (2. parça)
- Listedeki yerler dışında serbest hedef; 2+ aktarma
- Betontaş Pazaryeri

## Anti-hedefler
- TomTom ücretsiz kotasını (2.500/gün) aşmak; sistem `tomtom_gunluk_limit` (2.000) altında kalmalı
- Az veriye dayanan öneriyi kesinmiş gibi sunmak: her önerinin kaynağı ve ölçüm sayısı belgede olmalı

## Yerler (config `yerler`)
| id | ad | araba hedefi (enlem, boylam) | eve giderken durak | evden gelirken durak |
|---|---|---|---|---|
| sirinyer | Şirinyer Aktarma | 38.3905, 27.1483 (mevcut) | 41172–41178, 41309, 41310 | aynı |
| radikal | Şirinyer Radikal | 38.3909, 27.1594 | 40013 | 40012, 40014 |
| hasanaga | Hasanağa Bahçesi | 38.3823, 27.1758 | 40739 | 40740, 40742 |
| tinaztepe | DEÜ Tınaztepe Yerleşkesi | 38.3685, 27.2108 | 41336, 40894, 41416 | aynı |
| evka1_pazar | Evka 1 Pazaryeri | — (araba yok, ~400 m) | 40652 | 40653 |

"Eve giderken durak" = `don` yönünde biniş; "evden gelirken durak" = `git` yönünde iniş (Kayra'nın tanımı). Ev: mevcut `konumlar.ev`; evin durakları mevcut `ev_duraklari` (Kolej 41351/41352).

## Ölçüm (bulut toplayıcı)
- **Araba:** ev↔{sirinyer, radikal, hasanaga, tinaztepe} = 8 yön, 15 dk'da bir, `maxAlternatives=2`, `instructionsType=text` (yol adları için). Her alternatif ayrı kayıt.
- **Yol kimliği:** alternatifin güzergahı ~300 m ızgarada örneklenip hash'lenir; aynı hash = aynı yol. Etiket: en uzun 2 yol adı ("Menderes Cd. + Şehitler Cd."). Yol listesi Firestore `trafik_yollar/{rota}` altında birikir.
- **Otobüs:** hatlar 875, 285, 284, 866, 104, 465, **304**; 20 dk'da bir (mevcut model + kalibrasyon + durak süreleri). 304 ESHOT konum ve statik veriye de eklenir.
- **Config değişikliği (kasıtlı):** `tomtom_aralik_dk` 10→15, `otobus_aralik_dk` 15→20.
- **ESHOT konum:** mevcut 1 dk'lık toplama aynen.

## TomTom geçmiş profili (gece)
Her gece, ertesi gün için 06:00–23:00 arası saat başı `departAt` sorguları: araba 8 yön (alternatifli) + otobüs 14 hat-yön. Yedi gecede tüm hafta dolar, sonra döner. Profil sorguları da `tomtom.cagir` + kalıcı sayaçtan geçer. Kayıt: araba `trafik_profil/araba_{hedef}_{yon}_{gun}_{HH}` (alternatifler + yol kimliği), otobüs `trafik_profil/hat_{hat}_{yon}_{gun}_{HH}` = tam `otobus.kayit` (durak süreleriyle, o saatin kalibrasyonuyla). Otobüs öğrenilmiş oranı hat-yön başına; araba oranı yol kimliği başına.

## Bekleme süresi
ESHOT konum izlerinden (mevcut `kalibrasyon.seferler`/`gecis_zamani`) her hat-yön × durak × saat dilimi için otobüs geçiş zamanları → ortalama sefer aralığı; beklenen bekleme = aralık/2. Veri yoksa 600 sn varsayılan (mevcut).

## Artımlı biriktirme (Firestore okuma kotası için)
Gece işi yalnızca **dünün** kayıtlarını okur (~1.500 belge) ve `trafik_kova/{anahtar}` belgelerine ekler: anahtar = `araba_{hedef}_{yon}_{yol_id}` veya `hat_{hat}_{yon}`; içerik kova başına son 8 değer (≈8 hafta) — araba için `sure_sn`, otobüs için durak birikimli süre listesi. 8 haftalık ham veri hiç yeniden okunmaz.

## Gece öneri üretimi (`oneri.py`, kalibre ile aynı gece tetiklemesi)
Kova: haftanın günü (1–7) × **30 dk** dilim (06:00–23:30) — araba 15 dk ve otobüs 20 dk ölçümü her kovaya en az bir kez düşer.
- Her (hedef, yön, mod, seçenek, kova): kendi ölçüm medyanı ve p80, n.
- Karar: n ≥ 3 → `kaynak: "olcum"` (medyan); değilse TomTom profili × o rota için öğrenilmiş oran (kendi/profil medyan oranı, yoksa 1) → `kaynak: "profil"`.
- Seçenekler: araba = her yol kimliği; otobüs = doğrudan hatlar + tek aktarma (mevcut `aktarma.secenekler`, bekleme = öğrenilmiş aralık/2).
- **Kapıdan kapıya:** otobüs `sure_sn` = evden/yerden ilk durağa yürüme + ilk durakta bekleme (aralık/2) + yolculuk(lar) + aktarma yürüme/bekleme + son duraktan hedefe yürüme (yürüme 1,2 m/sn, kuş uçuşu × 1,3). Araba `sure_sn` = sürüş (park hariç).
- Kova başına en fazla 3 araba, 5 otobüs seçeneği.
- Kova başına seçenekler süreye göre sıralı; `en_iyi`.
- Gün başına "en iyi çıkış pencereleri": araba ve otobüs **ayrı listeler** (yarıştırılmaz); her biri günün en kısa 3 kovası.

## Firestore sözleşmesi (uygulama okur)
`trafik_oneri/{hedef}_{yon}_{gun}` (`yon`: `git` = evden hedefe, `don` = hedeften eve; `gun` 1–7; belge başına tek gün, ~50 KB):
```
{ hedef, yon, gun, guncelleme, sema_surumu: 1,
  kovalar: { "08:00": { araba: [{yol_id, etiket, sure_sn, p80_sn, mesafe_m, kaynak, n}],
                              otobus: [{bacaklar:[{hat, binis, inis, sure_sn}], bekleme_sn, yurume_m, sure_sn, kaynak, n}] },
            ... },
  en_iyi: { araba: [{saat: "07:30", yol_id, sure_sn}], otobus: [{saat: "07:00", ozet, sure_sn}] } }
```
Canlı: uygulama "şimdi" için mevcut `trafik_son` (otobüs) ve kendi TomTom anlık sorgusunu kullanır (2. parça).

## Kota bütçesi (günlük)
Araba 8 × 72 = 576 · otobüs 14 × 54 = 756 · profil (22 sorgu × 18 saat) = 396 · uygulama canlı ~100 → ~1.830 < 2.000. Uygulamanın canlı sorguları da aynı anahtarı kullandığı için 2. parçada `trafik_sayac`'a yazmalı.

## Yaklaşımlar
1. Yalnızca kendi ölçümleri — doğru ama 3–4 hafta öneri yok.
2. Yalnızca TomTom profili — ilk gün hazır ama kişisel/otobüs gerçeğini bilmez.
3. **Seçilen: ikisi birden** — profil ile başla, kova başına n ≥ 3 olunca kendi ölçüm; canlı kontrol uygulamada.

## Builder'a kalan
Izgara boyutu/hash ayrıntısı, dosya bölünmesi, test biçimi, profil sorgularının gece içinde aralıklandırılması.
