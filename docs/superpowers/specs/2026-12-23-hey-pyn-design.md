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
| Vosk "hey" duyduktan 0,3 ve 0,6 sn sonra | 0,70 |
| Sessizlikten sonra biri konuşmaya başlayınca 0,9 / 1,2 / 1,6 sn sonra | 0,85 |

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
8 bit ağırlıklarla 69 KB. numpy ile bir bakış 2 ms; kodlayıcıyla birlikte 60–170 ms (tek işlemci çekirdeği).

Eğitim: 7.071 aday (1.759'u söz).

- **Söz ve benzerleri:** Supertonic 3 (7 ses, ikişer ikişer karıştırılarak) ve Piper `en_US-libritts_r` (800 konuşmacı;
  LibriTTS-R, CC BY 4.0). "Payn, Pin, Payın, Peyn, Pyn, Payin" okunuşları; "Hey Aynur, Hey bayan, Hey plan ne…" gibi
  benzerler. Rastgele hız, perde, yankı, fan ve arka plan konuşması.
- **Gerçek konuşma:** FLEURS Türkçe eğitim bölümü (Google, CC BY 4.0), 73 dakikadan uzun; Vosk'un yanıldığı her an.

Hiçbir kullanıcının sesi yok.

## Ölçüm

Sınavdaki seslerin hiçbiri eğitimde yok.

| | Önce | Sonra |
| --- | --- | --- |
| "Hey Pyn" deyince açıldı, Türkçe yapay sesler | 34/60 | 59/60 |
| Aynısı, hiç duyulmamış 52 konuşmacı | küçük model yalnız 35'ini duydu | 50/52 |
| Benzer sözde yanlış açıldı | 10/72 | 4/72 |
| Gerçek Türkçe konuşmada yanlış açıldı | | 24 dakikada 0 |
| Sözün bitişinden pencereye | 1,1–1,2 sn | 0,2–0,3 sn |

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

## Bilinen sınırlar

- Gerçek insan sesiyle "Hey Pyn" denenmedi; elde yalnız yapay sesler var.
- "Hey payını al", "Hey parayı ver", "Hey peynir al" bazen açabiliyor.
- Bir yapay ses (MMS) "Hey Payn"i anlaşılmaz okuyor; onda 6 sözün hiçbiri açılmadı.
- "Pyn, not al" eski yoldan gidiyor; aynı ağ ona da öğretilebilir.
