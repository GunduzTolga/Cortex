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
- **Konuşmak yerel.** Pyn'in doğal sesi (Supertonic 3, aşağıda) kuruluysa cevabı o okur. Kurulu değilse Chromium'un
  `speechSynthesis`'i, yalnız `localService` olan seslerle (Windows'ta ayarlardan eklenen Microsoft sesleri, örneğin
  Türkçe "Tolga"). Bulut sesi hiçbir zaman kullanılmaz. Pencerenin dilinde hiç ses yoksa sohbet sessiz sürer, cevap
  ekranda okunur ve bu söylenir.
- **Mikrofon uygulamanın gizli kayıt penceresi.** Uyandırma bağlantısının kullandığı pencere (`micWindow.ts`,
  `cortex-mikrofon` oturumu) çağrıya da ses verir; iki dinleyici aynı mikrofonu paylaşır. Çağrı sürerken yakala'nın
  uyandırma dinleyicisi dinlenmeye alınır (`masaustu.json` `dinle: false`), çağrı bitince geri döner.
- **Yalnız Windows.** Sesle yazma gibi: Linux ve macOS'ta Konuş düğmesi çıkmaz.

## Akış

```
Konuş ─► [yükleniyor] ─► dinliyor ─► (konuşma + 0,7–1,8 sn ara) ─► yazıyor ─► düşünüyor ─► konuşuyor ─► dinliyor …
                             ▲                                                      │            │
                             └──────────── araya giren söz (doğal sesle) ◄──────────┴────────────┘
                                                                                    └─► kart bekliyor (elle cevaplanır)
```

- **Dinliyor:** küre sesle büyüyüp küçülür. Yardımcı 30 ms'lik dilimlerle bakar; konuşmanın ardından gelen
  ara yeterince uzunsa söylenen biter (`duydu`). Aranın ne kadar bekleneceği söylenene bağlıdır, aşağıda. 30 saniyeyi aşan konuşma parça parça yazılır (`devam`). 10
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

Konuşurken küreye dokunmak Pyn'i susturur; cevabın kalanı ekranda okunur. **Sessize al** mikrofonu bırakır (kayıt
penceresi kapanır), **Bitir** çağrıyı bitirir; başka bir sohbete geçmek de bitirir.

## Söz kesme ve hız (22 Aralık 2026)

Geliştiricinin isteği: "sesli konuşma ve sesli cevap işi ChatGPT yada gemini gibi çalışabilirse harika olur".

**Araya girilebilir, Pyn doğal sesiyle konuşuyorsa.** Doğal sesi Cortex'in penceresi çalar; mikrofon da
Chromium'un yankı gidermesiyle (`echoCancellation`) açılır ve Pyn'in sesi kayıttan çıkarılır. Yardımcıya bir kez
`{"komut": "dinle", "hizli": true}` denir ve cevap boyunca dinlemeyi sürdürür. Windows'un sesi (`speechSynthesis`)
yankı gidermeye girmez: o seste sıra korunur, Pyn cevap verirken duyulan gönderilmez.

Ölçüm (sanal oda, Electron 43, hoparlörden mikrofona 60 ms gecikme): yankı gidermesiz Pyn'in sesi kayıtta −19…−30 dB,
gidermeyle −80…−94 dB; aynı anda konuşan kişinin sesi −17…−24 dB'de kalıyor.

Giderme her an kusursuz değildir: aynı odada, kişi konuştuktan sonraki cevabın ilk yarım saniyesinde Pyn'in sesi
−20…−30 dB'ye kadar sızdı (Piper'da da, şimdiki seste de). Pyn susunca yankısı da biter, insan ise konuşmayı sürdürür;
yardımcının `sustu` değeriyle (son sesten bu yana geçen süre) ikisi ayrılır. Boş duraklama böylece 1–3 saniyeden
yaklaşık yarım saniyeye indi.

Kişi Pyn'in üstüne konuşmaya başladığı anda Pyn'in sesi 30 ms'de kısılıp durur, kaldığı yer saklanır. Sözün yazısı
gelince karar verilir (`spokenOver`, `shared/voiceCall.ts`):

| Duyulan | Ne olur |
| --- | --- |
| Pyn susunca 0,25 saniye içinde kesilen ses (kendi yankısı, kısa bir öksürük) | Yazıyı beklemeden, yaklaşık yarım saniyede kaldığı yerden sürer |
| Hiçbir söz (öksürük, kapı) | Pyn kaldığı yerden sürer |
| "Hı hı", "evet", "tamam" | Kaldığı yerden sürer; Pyn bir şey sorduysa bu bir cevaptır, gönderilir |
| Pyn'in o an söylediklerinin aynısı (yankı) | Kaldığı yerden sürer |
| "Dur", "yeter", "bir dakika", yalnız "Pyn" | Pyn susar, hiçbir şey gönderilmez, dinler |
| Başka her söz | Cevap durdurulur, söz yeni mesaj olur |

- **Araç neyin duyulduğunu bilir.** Kesilen cevaptan sonraki mesaja, kişinin son duyduğu cümle eklenir (`heardNote`);
  yoksa araç, söylenmemiş kısmı söylenmiş sayardı.
- **Yarım iş kesilmez.** Pyn bir şey yaparken (tarayıcıda bir adım, dosya yazma) söylenen söz işin bitmesini bekler;
  "dur", "hayır", "yanlış", "vazgeç" ile başlıyorsa hemen keser. Okuma, arama ve düşünme iş sayılmaz.
- **İzin kartı sesle cevaplanmaz.** Kart ekrandayken söylenen "evet" hiçbir şeyi onaylamaz.
- **Kendi sesini duyan bir düzende sıraya dönülür.** İki kez yankı ya da art arda iki boş ses kesintisi olursa
  çağrının kalanı sırayla sürer.

**Daha kısa bekleme.** Yardımcı 0,45 saniyelik bir arada söyleneni taslak olarak yazar; ara sürerken yazı hazırdır.
Bitmiş görünen bir cümle ("…?", nokta) 0,7 saniyede, belirsiz olan 1,0 saniyede, yarım kalan ("… ve", "… için",
virgül) 1,8 saniyede biter (`call_pause`). Kişi arada konuşmayı sürdürürse taslak atılır. Son yazma 1,5 saniyeden uzun
sürdüyse taslak yazılmaz: yavaş işlemci aynı sözü iki kez yazmasın. Düşünürken sürdürülen söz de kaybolmaz: başlayan
cevap durdurulur, kalan söz gönderilir.

**Adımdan önce söylenir.** Pyn'in bir araç adımından önceki sözü ("Takvimine bakıyorum") adım başlarken okunur; önceden
adımın bitmesini beklerdi.

**Pencere küçültülünce çağrı sürer.** Chromium gizli pencerenin karelerini durdurur, cevap sohbete kare kare girer;
çağrı boyunca bu kısıtlama kapatılır.

## Pyn'in doğal sesi

İlk denemede Piper vardı; geliştirici "çok robot gibi" buldu. Yerine ölçülerek seçilen **Supertonic 3** kondu. Seçim,
ölçüm, kurulum, rakamların okunuşu ve lisanslar: [2026-12-22-pynin-sesi-design.md](2026-12-22-pynin-sesi-design.md).
Çağrının içinde:

- **Yardımcı konuşur.** Çağrıda yardımcı kurulu sesi yükler (`hazir` olayında `konusur: ["tr", "en"]`). Pencere
  her cümleyi numarasıyla verir: `{"soyle": metin, "no": n, "dil": "tr"}`; yardımcı ayrı bir iş parçacığında yazar,
  sesi en çok 1 saniyelik parçalar halinde `ses_parcasi` (`hz`, base64 16 bit) olarak gönderir, sonra `soylendi`.
  Yazamazsa `soylenemedi`. `{"komut": "sus"}` sıradakileri atar (kuşak numarası artar, eski cümlenin parçaları
  gönderilmez).
- **Pencere çalar.** `PynSpeaker` (`src/chat/speaker.ts`) parçaları Web Audio ile art arda çalar; ilk parçada
  küre "konuşuyor" olur, son parça çalınınca yeniden dinler. Durdurulunca ses hemen kesilir, yardımcı susturulur,
  geç gelen parçalar çalınmaz.
- **Windows'un sesi yedek.** Bir cümle söylenemezse ya da yardımcı 10 saniye ses vermezse, çalınan ses bitince o
  cümle ve kalanı Windows'un sesiyle okunur; çağrının geri kalanı da öyle sürer.
- **Adlar okunduğu gibi.** Ses motoruna giden cümlede adlar söylendiği gibi yazılır (`saidAs`: Pyn → Payn, Cortex →
  Korteks, Claude → Klod, Codex → Kodeks; İngilizcede Pyn → Pine). Ekranda yazı değişmez.

## Parçalar

| Yer | Ne yapar |
| --- | --- |
| `template/.claude/scripts/beyin_v3_ses.py` | `PushFeed` (stdin'den gelen 16 kHz int16 sesi kaydediciye verir), `converse()` (dinle/dur/kapat komutları, `hazir`, `dinliyor`, `seviye`, `duydu`, `metin`, `hata`), `start_call()`, `ses sohbet` komutu, `ses durum` içinde `sohbet: true` |
| `electron/services/voiceCall.ts` | yardımcıyı başlatır, olaylarını pencereye iletir, mikrofon sesini `{"ses": base64}` satırı olarak yazar; bir çağrı bir anda; eski motor ("invalid choice: 'sohbet'") "Cortex'i güncelle" der |
| `electron/services/micWindow.ts` | gizli kayıt penceresinin sesini uyandırma bağlantısına ve çağrıya dağıtır; çağrı bitince pencere hemen kapanır |
| `electron/services/setup.ts` | `voiceCallLaunch()`: `python beyin.py ses sohbet` (yalnız Windows); `ses durum`'daki `sohbet`ten `voice.calls` |
| `shared/voiceCall.ts` | olay türleri, yardımcının JSON'unun çevirisi, cevabın sesli okunacak cümlelere bölünmesi, `SPOKEN_NOTE` |
| `src/chat/voiceCallStore.ts`, `VoiceCall.tsx`, `speaker.ts` | çağrının durumu, küre ve düğmeler, yerel sesle okuma; `PynSpeaker` ve `WebAudioPlayer` doğal sesi çalar |
| `beyin_v3_ses.py` (doğal ses) | `install_natural`, `uninstall_natural`, `natural_status`, `ses dogal-ses kur/kaldir`; yardımcıda `PynVoice`, `Talker`, `--konus-dene` |
| `beyin_v3_okunus.py` | rakam, saat, para ve kısaltmaların Türkçe okunuşu (`spoken`) |
| `electron/services/setup.ts`, `SetupSections.tsx` | `installNaturalVoice`, `removeNaturalVoice`, Ayarlar'daki "Pyn'in sesi" bölümü |

## Güvenlik ve gizlilik

- **Ses bilgisayardan çıkmaz ve diske yazılmaz.** Mikrofon sesi Electron'dan yardımcının stdin'ine gider, Whisper
  bellekte yazıya döker; okumayı Pyn'in yerel sesi ya da Windows'un yerel sesi yapar. Pyn'in sesi yalnız
  yardımcıdan pencereye stdout'tan gelir, diske yazılmaz.
- **Yazıya dökülen söz** her sohbet mesajı gibi seçilen araca gider: bulut aracında sağlayıcısına, yerel modelde
  bilgisayarda kalır.
- **Onaylar sesle verilmez.** "Evet" demek bir izin kartını cevaplamaz; bir oda sesi, televizyon ya da Pyn'in kendi
  sesi bir satın almayı onaylayamaz.
- **Mikrofon izni** Windows'unkidir (Gizlilik ve güvenlik → Mikrofon → masaüstü uygulamaları); kayıt penceresi
  yalnız kendi oturumunda mikrofona izin verir, uygulamanın penceresi ve tarayıcı paneli vermez.

## Dürüst sınırlar

- **Yalnız Windows**, sesle yazma kurulu olmalı. Linux'ta sesle yazma yok (Vulkan derlemesi Windows'a özel).
- **Windows sesleri robotik.** Microsoft Tolga anlaşılır ama doğal değil; doğal ses ayrıca kurulur
  (yaklaşık 415 MB).
- **Doğal ses Windows'ta gerçek bilgisayarda denenmedi.** Motor tarafı burada (Linux) gerçek modelle denendi; pencerede çalma sahte yardımcıyla ve testteki oynatıcıyla sınandı.
- **Uzun bir ara yine gönderir.** Cümle bitmiş görünüyorsa 0,7 saniye yeter. Sürdürülürse Pyn'in başlayan cevabı durur
  ve kalan söz gider; iki ayrı mesaj olur.
- **Araya girmek doğal ses ister.** Windows'un sesiyle sırayla konuşulur; susturmak için küreye dokunulur.
- **Alçak sesle ve açık hoparlörde söylenen kısa söz duyulmayabilir.** Sanal odada hoparlör sonuna kadar açık, kişi
  yarı seste iken "hı hı" hiç duyulmadı, uzun söz bir saniye geç kesti.
- **Kısa söz yanlış yazılabilir.** Whisper `small` "Tamam, yeter"i bir denemede "Umum yeter" yazdı ve mesaj olarak
  gitti; Pyn yine sustu. Ekran kartındaki büyük model daha iyi yazar.
- **Aracın düşünme süresi kalır.** Cevabın ilk sözü seçilen modelin hızına bağlıdır; burada kısalan, onun önündeki
  ve arkasındaki beklemedir.
- **Model her çağrıda yüklenir:** işlemcide birkaç saniye sürer; ekran kartında daha kısa.
- **İki Whisper:** yakala'nın dinleyicisi çalışıyorsa çağrı süresince bellekte ikinci bir model durur.
- **Gerçek mikrofonla ve Windows'ta denenmedi.** Linux'ta sanal bir odada gerçek Whisper (`small`, işlemci), gerçek
  Supertonic 3, uygulamanın kayıt penceresi ve çağrının kendi koduyla uçtan uca denendi; sohbetin cevabı hazır metindi.
  Diğer testler yardımcının yerine geçen bir betikle ve Chromium'un sahte mikrofonuyla yapılır (aşağıda).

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
  ulaşır, söylenen "Sesle söylendi" işaretiyle sohbete düşer ve cevap gelir, cevap boyunca dinlemeyi sürdürür, Sessize al mikrofonu
  bırakır, Bitir yazma kutusunu geri getirir ve yardımcıyı kapatır.
- **Hız, motor (`ConverseTest`):** taslak sonuç olur, ikinci kez yazılmaz; taslaktan sonra konuşmayı sürdüren sözü
  birlikte yazılır; yarım cümle daha uzun beklenir; yavaş işlemcide taslak yazılmaz; `call_pause` tablosu.
- **Söz kesme, masaüstü (`tests/voiceCallStore.test.ts`):** cevap boyunca dinler; söz Pyn'i durdurur ve duyulanla
  birlikte gider; öksürük, "hı hı" ve yankı kaldığı yerden sürdürür;
  Pyn'le birlikte biten ses beklenmeden geçilir; "dur" susturur; kısa aradan sonra sürdürülen
  söz; yarım iş; izin kartı; yankı sürerse sıraya dönüş; sessize alma; Windows'un sesi. `voiceCall.test.ts`: sözün
  neye sayıldığı, `hizli`, yankısız kayıt. `pynSpeaker.test.ts`: durdurma, sürdürme, neyin duyulduğu.
- **Doğal ses, motor (`NaturalVoiceTest`, `ConverseTest`):** lisans kurulumdan önce bilinir; sesle yazma kurulu
  değilse kurulmaz; kurulum sesi indirir, dener ve işaret dosyasını en son yazar; tam dosyalar yeniden
  inmez; deneme başarısızsa `natural_voice_failed`, ağ yoksa `natural_voice_network`, disk doluysa
  `natural_voice_disk_full`; kaldırma; yarım kurulum kurulu sayılmaz; ses tek commit ve sha256'ya bağlı;
  önceki Piper silinir; kadın ya da erkek sesi seçilir. Çağrıda:
  cümle 1 saniyelik parçalar ve `soylendi`, `sus` sıradakini atar, açılmayan ses `soylenemedi`, ses kurulu değilse
  `konusur: []`.
- **Doğal ses, masaüstü (`tests/pynSpeaker.test.ts`, `voiceCall.test.ts`, `setup.test.ts`):** cümleler numaralı ve
  adlar okunduğu gibi gider, parçalar sırayla çalınır, bitince boşta; durdurulunca geç gelen parça çalınmaz;
  söylenemeyen cümle ve 10 saniye sessizlik Windows'un sesine geçer; sahte yardımcıyla `soyle`/`sus`; durumun ve
  adımların okunuşu. e2e: Ayarlar'da ses lisansıyla görünür, kurulur, erkek sesi seçilir ve kaldırılır; çağrıda cevap `soyle` ile
  yardımcıya gider.
