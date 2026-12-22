# Pyn'in sesi: Supertonic 3 — tasarım ve ölçüm

Tarih: 22 Aralık 2026 · Dal: `ccr-b61c338d-h5vndi` · Sesli sohbetin devamı
([2026-12-18-sesli-sohbet-design.md](2026-12-18-sesli-sohbet-design.md)).

Geliştiricinin istekleri: "Ses çok robot gibi be.. daha gerçekçi olsun tonlamalar konuşma vs gerçek insan gibi olsun",
"yok ya localde olsun hepsi", "Sen kendin bul doğal bir ses Türkçeside iyi olsun".

## Karar

Pyn'in doğal sesi **Supertonic 3** (Supertone Inc.), başta kadın sesi (F1); Ayarlar'dan erkek sesi (M1) seçilir.
Piper'ın yerine geçer. Piper hiçbir yayımlanmış sürümde yer almadı, yalnız deneme derlemelerindeydi: yeni ses
kurulunca `piper` klasörü ve `piper-tts` paketi silinir.

## Ölçüm

Dinleyerek değil ölçerek seçildi. Bütün sesler aynı Türkçe metni okudu.

- **UTMOS** (1–5): insan dinleyicinin doğallık puanını tahmin eden model. Geliştiricinin daha önce dinleyip verdiği
  yargılarla sırası tuttu: beğendikleri 3,77–3,83, "robot gibi" dediği 3,53, "çok kötü" dedikleri 2,62–3,49.
- **Harf hatası:** dil modeli olmayan bir Türkçe dinleyicinin yanlış duyduğu harflerin payı. Kelimeyi tahminle
  tamamlamadığı için söyleyişin netliğini gösterir.

| Ses | UTMOS | Harf hatası | Not |
| --- | --- | --- | --- |
| **Supertonic 3, kadın (F1)** | **4,29** | %5,0 | seçilen |
| Supertonic 3, erkek (M1) | 4,06 | %7,2 | ikinci seçenek |
| Trendyol-TTS, en iyi örneği | 4,00 | %4,3 | 3,5 GB, ekran kartı ister |
| Piper, topluluk sesi | 3,83 | %6,6 | |
| XTTS v2 | 3,77 | %3,3 | ticari kullanım yasak, ekran kartı ister |
| Piper, DFKI (önceki) | 3,73 | %4,1 | "çok robot gibi"; ticari kullanım yasak |
| Chatterbox | 3,02 | %6,6 | |

Tek metindeki harf hatası farkları küçüktür (bir harf yaklaşık %0,7). Dört ayrı cümlenin ortalamasında F1 4,12 ve %0,6, M1 4,00
ve %1,7, önceki Piper sesi 3,73 ve %4,7 aldı.

**Hız** (4 çekirdekli sunucu, yalnız işlemci): yükleme 1 saniyenin altında, kısa cümle yaklaşık 0,5 saniyede, 8 saniyelik söz 2
saniyede hazır. Bellek yaklaşık 500 MB. Ekran kartı gerekmez, o yüzden AMD, NVIDIA ya da kartsız bilgisayarda aynıdır.

## Nasıl çalışır

- **Kurulum:** Ayarlar → Sesle yazma → **Pyn'in sesi** (`beyin.py ses dogal-ses kur`), yaklaşık 415 MB. Sesle
  yazmanın ortamına yalnız `onnxruntime` girer (Whisper'ın motoru onu zaten getiriyorsa indirilmez). Modelin sekiz
  dosyası Supertone'un deposunun tek bir commit'inden gelir (`PYN_REVISION`), her biri sha256'sıyla denetlenir
  (`PYN_FILES`). Türkçe ve İngilizce birer cümle denenir; `supertonic/kurulum.json` en son yazılır.
- **Kendi kodumuz:** `PynVoice` (yardımcıda) dört ONNX modelini doğrudan çalıştırır: süre, metin, 8 adımlık çizim, ses.
  Supertone'un `supertonic` paketinden (MIT) uyarlandı; paketin kendisi kurulmaz.
- **Sessizlik kırpılır.** Model her cümlenin başına yaklaşık 0,4, sonuna 0,6 saniyeye kadar sessizlik yazar; başta 0,05,
  sonda 0,25 saniye kalır. Pyn daha erken başlar, cümleler arası insan konuşmasındaki gibi olur.
- **Ses yüksekliği** sabit bir kazançla (2,2) artırılır; model alçak sesle yazar.
- **Rakamlar yazıya çevrilir** (`beyin_v3_okunus.py`): model kelimeyi iyi, rakamı kötü okuyor ("1.250 lira" → "bir iki
  yüz elli"). Sayı, sıra sayısı, saat, tarih, para, yüzde, birim, sürüm, kısaltma ve harf harf okunan adlar Türkçe
  sözle verilir: "14:30'da, 3.499,90 TL" → "on dört otuzda, üç bin dört yüz doksan dokuz lira doksan kuruş". Ekrandaki
  yazı değişmez.
- **Kadın / erkek:** `ses ayar --pyn-sesi kadin|erkek`; bir sonraki çağrıda geçerli olur.

## Lisans

| Ne | Lisans | Anlamı |
| --- | --- | --- |
| Supertonic 3 modeli ve sesleri | OpenRAIL-M | Ticari kullanım serbest. Aldatma, birini taklit etme ve lisansın saydığı diğer kötüye kullanımlar yasak; bu koşullar kullanana iletilir (Ayarlar'da yazar, metin modelle birlikte iner) |
| `supertonic` paketinden uyarlanan kod | MIT | Bildirimi `PynVoice` içinde durur |
| onnxruntime | MIT | pip ile iner |

## Dürüst sınırlar

- **Seçimi yapan dinleyip karar vermedi.** Puanlar bir tahmindir; son söz geliştiricinin kulağınındır.
- **Windows'ta gerçek bilgisayarda denenmedi.** Motor burada gerçek modelle (Linux) çalıştırıldı.
- **Harf harf okunan kısaltmalar** (GPU, CPU) kelimeler kadar net değil.
- **Duygu yönlendirilemez:** tonlamayı cümlenin kendisi belirler.
- **Yavaş işlemcide** ilk cümle gecikebilir; ses 10 saniye gelmezse Pyn Windows'un sesine geçer.
