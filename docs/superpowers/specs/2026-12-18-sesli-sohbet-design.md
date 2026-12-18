# Pyn ile sesli sohbet — tasarım

Tarih: 18 Aralık 2026 · Dal: `ccr-b61c338d-h5vndi` · Tarayıcı tasarımının 3. aşaması
([2026-12-18-tarayici-kullanimi-design.md](2026-12-18-tarayici-kullanimi-design.md)).

Kaynak: geliştiricinin isteği ve gönderdiği video: "mesela bu videoda canlı sohbet özelliği aşırı iyi.. bende bunun
gibi bir şey istiyorum". Videoda bir sesli asistan: ortada bir küre, "Listening" / "Speaking", altta "Mute" ve "End
call". Önceki bir kararı da: "yok ya localde olsun hepsi" (ses bilgisayardan çıkmaz).

## Karar

- **Sohbetin içinde, yazma kutusunun yerinde.** Yazma kutusunun yanında **Konuş** düğmesi var. Basınca kutunun yerini
  Pyn'in küresi, ne yaptığı, **Sessize al** ve **Bitir** alır. Konuşulanlar o sohbete mesaj olarak gider, cevap
  sohbette yazılırken sesli okunur; sohbetin her şeyi (araçlar, tarayıcı, izin kartları, notlar) aynen çalışır.
  "Uçak bileti bul" sesle söylenir, Pyn tarayıcıda adım adım yapar ve ne yaptığını söyler.
- **Duymak yerel Whisper.** Sesle yazmanın kurduğu Whisper kullanılır, ikinci bir indirme yok. Motorun ses yardımcısı
  yeni bir kipte çalışır: `beyin.py ses sohbet` yardımcıyı `--sohbet` ile başlatır, kendi stdin/stdout'unu ona verir.
- **Konuşmak Windows'un kendi sesleri.** Chromium'un `speechSynthesis`'i, yalnız `localService` olan sesler (Windows'ta
  ayarlardan eklenen Microsoft sesleri, örneğin Türkçe "Tolga"). Bulut sesi kullanılmaz. Pencerenin dilinde ses
  yoksa sohbet sessiz sürer, cevap ekranda okunur ve bu söylenir.
- **Mikrofon uygulamanın gizli kayıt penceresi.** Uyandırma bağlantısının kullandığı pencere (`micWindow.ts`,
  `cortex-mikrofon` oturumu) çağrıya da ses verir; iki dinleyici aynı mikrofonu paylaşır. Çağrı sürerken yakala'nın
  uyandırma dinleyicisi dinlenmeye alınır (`masaustu.json` `dinle: false`), çağrı bitince geri döner.
- **Yalnız Windows.** Sesle yazma gibi: Linux ve macOS'ta Konuş düğmesi çıkmaz.

## Akış

```
Konuş ─► [yükleniyor] ─► dinliyor ─► (konuşma + 1 sn sessizlik) ─► yazıyor ─► düşünüyor ─► konuşuyor ─► dinliyor …
                                                                                   └─► kart bekliyor (elle cevaplanır)
```

- **Dinliyor:** küre sesle büyüyüp küçülür. Yardımcı 30 ms'lik dilimlerle bakar; konuşma ve ardından 1 saniye
  sessizlik olunca söyleneni Whisper'a verir (`duydu`). 30 saniyeyi aşan konuşma parça parça yazılır (`devam`). 10
  saniye kimse konuşmazsa biriken oda sesi atılır.
- **Yazıyor → düşünüyor:** yazılan söz sohbete mesaj olarak gider. Mesaj sohbette "Sesle söylendi" işaretiyle,
  kişinin kendi sözleriyle görünür. Araca ayrıca İngilizce bir not eklenir: "sesli bir sohbette söylendi; kısa ve
  konuşur gibi cevap ver, tablo ve kod yok, ayrıntıyı sohbete yaz ve ekranda olduğunu söyle; bir şey yapmadan önce
  gerekeni sor" (`SPOKEN_NOTE`, `shared/voiceCall.ts`).
- **Konuşuyor:** cevap geldikçe tamamlanan cümleler sırayla okunur (`SpokenAnswer`). Okunmayanlar: kod blokları,
  tablolar (yerine bir kez "Ayrıntılar ekranda."), resimler, bağlantı adresleri, HTML, emoji. Wiki bağlantısının adı,
  bağlantının yazısı okunur; başlıklar ve maddeler kendi cümlesi olur. 260 karakterden uzun cümle virgülde bölünür.
- **Kart bekliyor:** cevap bir izin kartında durursa Pyn bunu bir kez söyler ("Onayın gerekiyor: kart sohbette."),
  küre "Seni bekliyor" der. Kart sesle cevaplanmaz: ekranda, elle. Cevaplanınca cevap sürer.
- **Cevap bitince** ve okunması da bitince yeniden dinler.

**Yarı çift yönlü.** Pyn düşünürken ya da konuşurken duyulan hiçbir şey gönderilmez: `speechSynthesis`'in yankı
giderme özelliği yok, Pyn kendi sesini duyup kendine cevap verirdi. Konuşurken küreye dokunmak Pyn'i susturur;
cevabın kalanı ekranda okunur. **Sessize al** mikrofonu bırakır (kayıt penceresi kapanır), **Bitir** çağrıyı
bitirir; başka bir sohbete geçmek de bitirir.

## Parçalar

| Yer | Ne yapar |
| --- | --- |
| `template/.claude/scripts/beyin_v3_ses.py` | `PushFeed` (stdin'den gelen 16 kHz int16 sesi kaydediciye verir), `converse()` (dinle/dur/kapat komutları, `hazir`, `dinliyor`, `seviye`, `duydu`, `metin`, `hata`), `start_call()`, `ses sohbet` komutu, `ses durum` içinde `sohbet: true` |
| `electron/services/voiceCall.ts` | yardımcıyı başlatır, olaylarını pencereye iletir, mikrofon sesini `{"ses": base64}` satırı olarak yazar; bir çağrı bir anda; eski motor ("invalid choice: 'sohbet'") "Cortex'i güncelle" der |
| `electron/services/micWindow.ts` | gizli kayıt penceresinin sesini uyandırma bağlantısına ve çağrıya dağıtır; çağrı bitince pencere hemen kapanır |
| `electron/services/setup.ts` | `voiceCallLaunch()`: `python beyin.py ses sohbet` (yalnız Windows); `ses durum`'daki `sohbet`ten `voice.calls` |
| `shared/voiceCall.ts` | olay türleri, yardımcının JSON'unun çevirisi, cevabın sesli okunacak cümlelere bölünmesi, `SPOKEN_NOTE` |
| `src/chat/voiceCallStore.ts`, `VoiceCall.tsx`, `speaker.ts` | çağrının durumu, küre ve düğmeler, yerel sesle okuma |

## Güvenlik ve gizlilik

- **Ses bilgisayardan çıkmaz ve diske yazılmaz.** Mikrofon sesi Electron'dan yardımcının stdin'ine gider, Whisper
  bellekte yazıya döker; okumayı Windows'un yerel sesi yapar.
- **Yazıya dökülen söz** her sohbet mesajı gibi seçilen araca gider: bulut aracında sağlayıcısına, yerel modelde
  bilgisayarda kalır.
- **Onaylar sesle verilmez.** "Evet" demek bir izin kartını cevaplamaz; bir oda sesi, televizyon ya da Pyn'in kendi
  sesi bir satın almayı onaylayamaz.
- **Mikrofon izni** Windows'unkidir (Gizlilik ve güvenlik → Mikrofon → masaüstü uygulamaları); kayıt penceresi
  yalnız kendi oturumunda mikrofona izin verir, uygulamanın penceresi ve tarayıcı paneli vermez.

## Dürüst sınırlar

- **Yalnız Windows**, sesle yazma kurulu olmalı. Linux'ta sesle yazma yok (Vulkan derlemesi Windows'a özel).
- **Windows sesleri robotik.** Microsoft Tolga anlaşılır ama doğal değil. Daha doğal yerel ses için sonraki adım
  Piper TTS (açık kaynak, yerel, Türkçe sesi var); bu aşamada eklenmedi.
- **1 saniyelik ara gönderir.** Düşünürken verilen uzun bir ara cümleyi yarıda gönderir; Pyn cevap verirken söylenen
  duyulmaz.
- **Sesle araya girilmez** (barge-in yok): susturmak için küreye dokunulur.
- **Model her çağrıda yüklenir:** işlemcide birkaç saniye sürer; ekran kartında daha kısa.
- **İki Whisper:** yakala'nın dinleyicisi çalışıyorsa çağrı süresince bellekte ikinci bir model durur.
- **Gerçek mikrofon ve gerçek Whisper'la Windows'ta denenmedi.** Testler yardımcının yerine geçen bir betikle ve
  Chromium'un sahte mikrofonuyla yapıldı (aşağıda).

## Test

- **Motor (`tests/v3_ses_test.py`, `ConverseTest`):** konuşma ve ara `duydu` + `metin` verir, mikrofonun adı
  söylenir; `dur` sesi atar, yeniden `dinle` önceki sesi atar; uzun konuşma parça parça yazılır; oda sesi atılır;
  stdin kapanınca çağrı biter; model açılmazsa `hata`; `PushFeed` base64'ü çözer; `start_call` stdin/stdout'u ve
  ortamı verir, sesle yazma kurulu değilse `ses sohbet` reddedilir.
- **Masaüstü (`tests/voiceCall.test.ts`):** olayların çevirisi, cümlelere bölme, markdown'ın okunmayanları, uzun
  cümle, cevabın olaylardan çıkarılması, int16 dönüşümü, eski motorun hatası; sahte yardımcıyla tam bir çağrı,
  açılamayan yardımcı, mikrofon sorunu, yeni çağrının eskisini bitirmesi. `tests/claudeChat.test.ts`: sesli mesaj
  işaretlenir ve araca not gider.
- **e2e ("Talking with Pyn", Windows'ta):** Chromium'un sahte mikrofonu (`--use-fake-device-for-media-stream`) ve
  sahte bir `ses sohbet` ile: Konuş düğmesi çıkar, küre dinler ve yazma kutusu gider, mikrofon sesi yardımcıya
  ulaşır, söylenen "Sesle söylendi" işaretiyle sohbete düşer ve cevap gelir, yeniden dinler, Sessize al mikrofonu
  bırakır, Bitir yazma kutusunu geri getirir ve yardımcıyı kapatır.
