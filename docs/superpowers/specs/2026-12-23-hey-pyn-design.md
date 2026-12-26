# "Hey Pyn"i sesinden tanımak ve cümleyi doğru yerde kesmek

## Sorun

**Söz.** Küçük Vosk modeli "hey" duyunca Whisper `base` son 4 saniyeyi yazıya döküyor, adı Pyn'e benziyorsa pencere
açılıyordu. Whisper "Pyn" diye bir ad bilmiyor: Türkçe konuşan üç yapay sesle 60 sözün 26'sında adı başka yazdı, her
denetim de yaklaşık bir saniye sürdü. Vosk da 97 yabancı sesin 17'sinde sözü hiç duymadı.

**Cümle.** Konuşma, "ses oda gürültüsünün beş katından yüksek" diye bulunuyordu. Türkçede cümlenin sonu (çoğu zaman
yüklem) alçak sesle söyleniyor. FLEURS'ten 60 gerçek insan kaydında, fan gürültüsüyle 33 cümlenin sonu kesildi; mikrofon
uzakta ve fan açıkken konuşmanın %36'sı Whisper'a hiç gitmedi.

## Karar

**Söz sesinden tanınır** (`beyin_v3_uyandirma.py`). Whisper `base` modelinin kodlayıcısı son 3 saniyeyi okur (75 an, 512
sayı); küçük bir ağ sözün orada olma olasılığını verir. Yazıya dökme yok. Yeni bir indirme yok, yalnız NVIDIA kartlı
bilgisayara da `base` iniyor (yaklaşık 150 MB).

Ne zaman bakılır:

| An | Eşik |
| --- | --- |
| Vosk "hey" duyduktan 0,3 ve 0,6 sn sonra | 0,60 (1.0.79'a kadar 0,70) |
| Sessizlikten sonra biri konuşmaya başlayınca 0,9 / 1,2 / 1,6 sn sonra | 0,70 (1.0.79'a kadar 0,85) |

İkinci yol, Vosk'un hiç duymadığı sesler için. Bakış dinleyicinin kendi sesi üstünde yapılır: söz değilse kayıt açılmaz,
simgede bir şey görünmez. "Pyn, not al" eskisi gibi Whisper'ın yazdığıyla doğrulanır. Ağ ya da `base` açılamazsa "Hey
Pyn" de öyle; `isci.log` söyler.

**Konuşmayı Silero bulur** (faster-whisper'ın içinde gelen `silero_vad_v6.onnx`): dikte, sesli sohbet ve toplantı.
Dikte edenden 24 dB alçak bir ses (televizyon, yan oda) konuşma sayılmaz. Algılayıcı arka planda açılır; o gelene kadar
ya da açılamazsa eski kural geçerlidir.

Alınmayanlar: openWakeWord'ün hazır özellik modelleri (lisansı CC-BY-NC-SA diye de anılıyor), Porcupine (hesap ve anahtar
ister, ses modeli onların sunucusunda eğitiliyor).

## Ağ

512 → 32 → zaman boyunca 5'lik evrişim (artık bağlantılı) → 11'lik evrişim → en yüksek an → olasılık. Üç ağın ortalaması,
8 bit ağırlıklarla 69 KB. Hesap ses yardımcısında numpy ile yapılır (motorun kendisi yalnız Python kütüphanesini kullanır), bir bakış 2 ms; kodlayıcıyla birlikte 60–170 ms (tek işlemci çekirdeği).

Eğitim: 7.071 aday (1.759'u söz).

- **Söz ve benzerleri:** Supertonic 3 (7 ses, ikişer ikişer karıştırılarak) ve Piper `en_US-libritts_r` (800 konuşmacı;
  LibriTTS-R, CC BY 4.0). "Payn, Pin, Payın, Peyn, Pyn, Payin" okunuşları; "Hey Aynur, Hey bayan, Hey plan ne…" gibi
  benzerler. Rastgele hız, perde, yankı, fan ve arka plan konuşması.
- **Gerçek konuşma:** FLEURS Türkçe eğitim bölümü (Google, CC BY 4.0), 73 dakikadan uzun; Vosk'un yanıldığı her an.

Hiçbir kullanıcının sesi yok.

## Ölçüm

Sınavdaki seslerin hiçbiri eğitimde yok.

"Hey Pyn" deyince pencere açıldı mı, motorun kendi koduyla (temiz, kısık, yankılı, fanlı ve arkada konuşma olan odalar):

| Ses | Önce | Sonra |
| --- | --- | --- |
| Supertonic, 3 ses | 34/60 | 38/40 |
| Piper LibriTTS-R, 104 konuşmacıdan | ölçülmedi; Vosk 52 sözün 35'ini duydu | 66/69 |
| Piper `tr_TR-dfki` (başka motor) | 34/60 | 22/25 |
| MMS (sözü anlaşılmaz okuyor) | 7/60 | 9/17 |

Açılmaması gerekenler:

| | Sonra |
| --- | --- |
| Bilerek seçilmiş benzer sözler ("Hey payını al", "Hey pencereyi kapat", "Hey Kim") | 16/258 açıldı |
| Gerçek Türkçe konuşma (FLEURS, 109 kayıt) | 24 dakikada 0 |

Sözün bitişinden pencereye, baştan sona denemede: önce 1,1–1,2 sn, sonra 0,2–0,3 sn.

Cümle kesme, 40 gerçek insan kaydı:

| | Kesik cümle sonu, önce | sonra | Yazıya gitmeyen konuşma, önce | sonra |
| --- | --- | --- | --- | --- |
| Yakın mikrofon, sessiz oda | 1 | 0 | %0,1 | %0 |
| Fan açık | 25 | 0 | %7 | %0 |
| Mikrofon uzakta, fan açık | 35 | 0 | %44 | %0 |

Whisper `small`ın yazdığı, 39 gerçek kayıt, 638 kelime:

| | Kelime hatası, önce | sonra | Son kelimesi doğru cümle, önce | sonra |
| --- | --- | --- | --- | --- |
| Sessiz oda | %17,6 | %18,2 | 33 | 32 |
| Fan açık | %32,9 | %24,9 | 16 | 28 |
| Mikrofon uzakta, fan açık | %58,9 | %30,4 | 6 | 23 |

Sessiz odadaki fark dört kelime: aynı ses birkaç milisaniye farklı kesilince model arada bir harfi başka yazıyor.

## Kendi sesinle öğretme (1.0.77)

Ağ bazı seslerde zorlanıyor: şive, sözün başka söylenişi, Bluetooth kulaklığın dar bandı. Kişi sözü 6 kez söyler, sonra
12 saniye sıradan cümle okur. Yalnız ağın son katmanı (ağ başına 353 sayı) uyarlanır: söylenen sözlerden emin olsun,
okunan cümlelerden ve ağla gelen 64 sıradan konuşma anından (FLEURS) olmasın, eski ağırlıklardan da uzaklaşmasın. Hesap
0,1 saniye sürer.

Zor seçilmiş 16 yapay kişi (MMS, dfki ve aksanlı LibriTTS-R sesleri; "Hey Pıyn", "Ey Payn", "He Pan" gibi söyleyişler;
altısında Bluetooth kulaklık gibi dar bant). Öğretme sessiz odada, ölçü temiz, kısık, yankılı, fanlı ve konuşmalı odalarda:

| | Öğretmeden | Öğretince |
| --- | --- | --- |
| Zor 16 kişi, "Hey Pyn" açtı | 80/160 | 131/160 |
| Zaten iyi tanınan 16 kişi | 151/160 | 152/160 |
| Zor kişilerin kendi benzer sözleri açtı | 14/80 | 21/80 |
| Başkalarının gerçek konuşması (22 dk × 16 kişi) | 0 | 0 |

Son satırda hazır 64 an, ölçüden ayrı kayıtlardan seçildi; ürünle gelen 64 an bütün kayıtlardan. Eşiği kaydırmak
denendi (103/160, saatte 0,6 yanlış açılma) ve bırakıldı.

Öğretme yalnız işe yararsa kaydedilir: söylenen sözlerden hiçbiri kaybolmamalı, okunan cümleler pencereyi eskisinden çok
açmamalı. Dosya, ağın özetini de taşır; ağ değişince eskisi kullanılmaz.

Gerçek uygulamada, sanal mikrofonla ve en zor sesle: 5 sözden öğretmeden önce 1'i, öğrettikten sonra 5'i açtı.

## Konuşurken kendiliğinden açılma (1.0.80)

Bir kullanıcıda pencere, yanında konuşulurken 5–10 dakikada bir kendiliğinden açılıyordu. Yukarıdaki "0 yanlış açılma"
FLEURS'le ölçülmüştü: tek kişinin okuduğu tek cümleler. Karşılıklı konuşmada insanlar susup yeniden başlar ve ağ her
başlangıçta üç kez bakar (saatte yaklaşık 2.200 bakış). Sınav bunu hiç denememişti.

Yeni sınav: YODAS2'den (CC BY 4.0) 57 ayrı videoda 3,1 saat gerçek Türkçe konuşma, 24'ü uzaktan, fanlı ya da kısık olarak bir
kez daha (1,3 saat). Motorun kendi dinleyicisiyle:

| Saatte yanlış açılma | 1.0.79 | 1.0.80 |
| --- | --- | --- |
| Öğretilmemiş ağ | 1,6 (3,1 saatte) | 0 (4,5 saatte) |
| Öğretilmiş, zaten iyi tanınan 16 kişi, ortalama | 3,4 | 0 |
| Öğretilmiş, zor tanınan 16 kişi, ortalama | 5,4 (en çok 18) | 0,5 (en çok 2) |

"Pyn, not al" aynı konuşmada sorun değil: küçük model saatte yaklaşık 300 kez "not al" sandı, Whisper'a sorulan
147 adayın (29 dakika) hiçbiri pencereyi açmadı.

Ne değişti:

- Ağ, sınavdakilerden ayrı 105 videodan 5,6 saatlik konuşmayla (her bakış bir örnek, ayrıca 50'si gürültülü odada) yeniden eğitildi.
- Eşikler ona göre 0,60 ve 0,70. Sözü tanıma aynı kaldı: motorun kendi dinleyicisinden geçirilen aynı 192 sözde 161 yerine 163; benzer
  sözlerde ikisi de 31/384.
- Öğretmede kaçınılan 64 an artık bu konuşmanın en yanıltıcı anları. Öğrenilen, onları izin verilenden (0,5) çok yaklaştırırsa payı küçültülür.
- Zor 16 kişide öğretince 73/160 yerine 138/160 tanınıyor.

Denenip bırakılanlar: iki bakış birden istemek, yalnız eşiği yükseltmek (zor sesler kayboluyor), öğretmede 160 ya da 320 an ve
daha yumuşak öğretme (sonuç aynı).

Sınırı: 4,5 saatte sıfır, gerçek oranın saatte 0,7'nin altında olduğunu gösterir, sıfır olduğunu değil. Eşik de bu sınava
bakılarak seçildi. Öğretilen kişiler yapay ses.

## Bilinen sınırlar

- Gerçek insan sesiyle "Hey Pyn" denenmedi; elde yalnız yapay sesler var.
- "Hey payını al", "Hey pencereyi kapat", "Hey parayı ver" bazen açabiliyor.
- "Pyn, not al" eski yoldan gidiyor; aynı ağ ona da öğretilebilir.
