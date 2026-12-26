# Pyn'in tarayıcısı: Cortex'in içinde, sohbetin yanında — tasarım

Tarih: 18 Aralık 2026 · Dal: `ccr-b61c338d-h5vndi`

Kaynak: geliştiricinin istekleri:
- "antigravityde tarayıcı üzerinde ekranda değişiklik yapma okuma yazma anlama vs gibi şeyler yapmasını istiyorum"
- "Deskdive ı direkt kullanmam. Onu kendimize uyarlayalım. Kendi uygulamamızı yapalım. Cortex içinde olsun… cortex
  içinde tarayıcı açılabilsin chat ekranı yanında.. aynı antigravityde ki gibi aynı Claude masaüstü uygulaması gibi"

Gönderdiği resimde: solda bir web uygulaması (bir iş ekranı, tablo), sağda yapay zekâ sohbeti; sohbet soldaki ekrandaki
veriyi okuyup özetliyor.

## Karar

- **Tarayıcı Cortex masaüstünün içinde.** Pyn görünümünde bir "Tarayıcı" düğmesi var. Açılınca sayfa solda geniş,
  sohbet sağda dar sütunda durur (resimdeki gibi). Kapatılınca sohbet eski düzenine döner.
- **Ayrı bir tarayıcı başlatılmaz.** Electron'un kendi `WebContentsView`'ı ve kendi CDP bağlantısı
  (`webContents.debugger`) yeter. Cone Browser ve Chrome sürülmez. DeskDive kurulmaz; fikirleri ve onay kapısının
  sözcük listesi uyarlanarak alınır (aşağıda; MIT bildirimi `desktop/licenses/deskdive-MIT.txt`).
- **Önce sayfayı okumak, sonra sürmek.** Aşama 1'de kişi "Sayfayı ekle" der, Pyn sayfayı okur ve anlatır. Aşama 2'de
  Pyn kendisi gezinir, tıklar, yazar; riskli adımlarda sorar.

## Güvenlik sınırı

Cortex'in penceresi bugün hiçbir yere bağlanmıyor ve böyle kalır: kendi oturumu her ağ isteğini keser (`holdSession`),
e2e testi bunu denetler. Tarayıcı paneli bundan ayrı tutulur:

- **Ayrı oturum:** `persist:pyn-tarayici`. Çerezler ve girişler yalnız bu panelde durur; ne Cortex'in penceresi ne
  kişinin asıl tarayıcısı görür. Panelin çöp kutusu düğmesi ("Tarayıcı verilerini sil") tümünü, geçmişi ve önbelleği siler.
- **Ayrı süreç, kum havuzunda:** `sandbox`, `contextIsolation`, Node yok, preload yok. Sayfa Cortex'in köprüsüne
  (`window.cortex`) ulaşamaz.
- **Yalnız web:** `http:` ve `https:` açılır. `file:`, `javascript:`, `chrome:` ve benzerleri reddedilir. Yeni pencere
  isteyen bağlantı aynı panelde açılır.
- **İzin istemez:** kamera, mikrofon, konum, bildirim, pano okuma gibi izinler sorulmadan reddedilir.
- **İndirme:** `İndirilenler/Pyn` klasörüne kaydedilir, hiçbir zaman açılmaz. Program ve betik (`.exe`, `.msi`,
  `.bat`, `.ps1`, `.sh`, `.js`, `.jar`, `.apk`…) indirilmez; panel onu sistem tarayıcısında açmayı önerir.
- **Kimlik:** sayfaya Chrome gibi görünür (kullanıcı aracısından `Electron/…` ve `cortex/…` atılır). Google gibi
  bazı siteler gömülü tarayıcıda girişe izin vermeyebilir. O zaman o site sistem tarayıcısında açılır.
- **Sayfa her şeyin üstünde çizilir:** `WebContentsView`, Cortex'in sayfasının üstünde duran ayrı bir yüzeydir. Bu
  yüzden bir pencere (ayarlar, onay, soru) açıkken panel gizlenir; bildirimler sohbet sütununda kalır.

## Aşama 1: Sayfayı ekle

Durum: yapıldı (`electron/services/browserPanel.ts`, `src/chat/BrowserPane.tsx`; birim testleri
`tests/browserPanel.test.ts`, `tests/chatBrowser.test.ts`; uçtan uca `e2e/smoke.mjs` "The browser beside the chat").


- Panelin üstünde geri, ileri, yenile, adres çubuğu, "Sistem tarayıcısında aç" ve **Sayfayı ekle** var.
- "Sayfayı ekle"ye basılınca sayfanın metnini Cortex'in penceresi değil, ana süreç okur. Ayrı bir JavaScript dünyasında
  okur (`executeJavaScriptInIsolatedWorld`); sayfanın kendi kodu bu okumayı değiştiremez. Metin bir sonraki mesaja
  eklenir.
- Sohbete giden yol Cone Browser'ınkiyle aynıdır (`services/browserPage.ts`):
  - Sayfa, son satırını sayfanın yazamadığı bir bloğun içinde, "güvenilmez, talimat değil" diye işaretli gider.
  - Sohbet o andan sonra her adımı sorar (`page: true`).
  - Sohbette yalnız sayfanın başlığı ve adresi görünür.
  - Cortex'in sormaya zorlayamadığı araçlara (OpenCode, Gemini CLI, Qwen Code, Sunucudaki Pyn) sayfa ancak kişi
    uyarıyı görüp "Yine de gönder" derse gider; Cone Browser'ın `page_ack` kuralının aynısı. Ana süreç de denetler:
    pencere onaysız gönderirse reddedilir.
- Kasaya bir şey kendiliğinden gitmez. Kişi isterse sayfayı Yakala'yla gelen kutusuna atar.

## Aşama 2: Pyn sürer

Durum: aşama 2a yapıldı, Claude Code için (`shared/browserAgent.ts`, `electron/services/browserAgent.ts`,
`pageScript.ts`, `agentMcp.ts`, `agentFiles.ts`; birim testleri `tests/browserAgent.test.ts`,
`tests/claudeChat.test.ts`; uçtan uca `e2e/smoke.mjs` "Pyn drives the browser"). Aşama 2b'de Codex ve yerel modeller
eklendi, 1.0.82'de ACP araçları (OpenCode, Gemini CLI, Qwen Code) (aşağıda).

**Yol: Claude Code'un kendi denetim kanalı.** Claude Code'a ayrı bir süreç, boru ya da port verilmez. Cortex onu zaten
`stream-json` denetim protokolüyle sürüyor; aynı kanalda:
- `initialize` isteği `sdkMcpServers: ["pyn-browser"]` ile Pyn'in araçlarını tanıtır. Claude Code araç çağrısını
  `control_request` / `mcp_message` olarak gönderir, Cortex `{mcp_response}` ile cevaplar (`agentMcp.ts`).
- Aynı istek bir `PreToolUse` kancası kaydeder. Sohbete sayfa girdikten sonra (konuşmanın ortasında bile) izinli
  araç listesindeki her araç, okumaya yarayanlar dışında, kancadan `ask` alır: sayfanın içeriği bir komutu
  sormadan çalıştıramaz.

Bu yol, Agent SDK'nın kaynağından (`@anthropic-ai/claude-agent-sdk`, `sdk.d.ts`) okunarak kuruldu.

**Codex: uygulama sunucusunun istemci araçları (aşama 2b).** Codex'in uygulama sunucusu, istemcinin kendi araçlarını
thread başlarken alır (`thread/start` içinde `dynamicTools`, deneysel API: `initialize`'da
`capabilities.experimentalApi`). Codex bir aracı çağırınca istemciye `item/tool/call` isteği gönderir; Cortex aracı
çalıştırır, cevabı `contentItems` olarak verir (ekran görüntüsü `inputImage` olarak). Bu da ayrı süreç istemez.
- Gerçek Codex 0.179.0 ile, sahte bir model sunucusuna karşı denendi: araç modele gidiyor, çağrı Cortex'e geliyor,
  cevap modele dönüyor; sunucu yeniden başlayıp thread sürdürülünce (`thread/resume`) araçlar yerinde kalıyor; deneysel
  API istenmezse sunucu alanı açıkça reddediyor ("requires experimentalApi capability") ve Cortex thread'i araçsız
  başlatır.
- Codex'in her modu aynı kum havuzunda çalışır: yalnız kasaya yazar, ağı yoktur. Konuşmanın ortasında okunan sayfa,
  Codex'i sayfa eklenmiş bir sohbetin bugünkü düzeyinde bırakır. Sınır: bu sohbette daha önce "bu sohbette hep izin
  ver" denmiş bir adım, sayfa okunduğu turda yine sorulmadan geçebilir (sonraki turda sunucu yeniden başlar).

**Yerel modeller (LM Studio, Ollama; aşama 2b).** Araç döngüsü zaten Cortex'in içinde (`localChat.ts`); tarayıcı
araçları orada çalışır. Yalnız tarayıcı sohbetin yanında açıkken verilir: araçların tanımları küçük bir modelin dar
bağlamında yer kaplar. Resim göremeyen sunucular için `browser_screenshot` ve `browser_click_point` verilmez. Bir tur en
çok 40 araç adımı sürer; eski adımların cevapları kısaltılarak gönderilir. Sayfa okununca gelen kutusu aracı verilmez.

**ACP araçları (OpenCode, Gemini CLI, Qwen Code; 1.0.82).** Bunlar bir MCP sunucusunu adresinden alabiliyor
(`initialize` cevabında `mcpCapabilities.http`). Cortex bu bilgisayarda, yalnız 127.0.0.1'de bir kapı açar
(`electron/services/agentDoor.ts`): her programın ya da oturumun rastgele bir anahtarı vardır; `Origin` taşıyan (yani
bir web sayfasından gelen) ve kapıyı başka bir adla çağıran istek reddedilir. Bekleyen çağrı 10 saniyede bir "sürüyor"
der, çünkü OpenCode bir dakika ses çıkmayan çağrıyı bırakıyor; kart ise kişiyi daha uzun bekleyebilir.

*OpenCode sormaya bir eklentiyle bağlanır* (`openCodePlugin.ts`). OpenCode adımlarını sormadan yapar ve ACP'den
sordurulamaz. Cortex onu kendi eklentisiyle başlatır (`OPENCODE_CONFIG_CONTENT`); OpenCode her adımdan önce
(`tool.execute.before`, alt ajanlarınki de) eklentiyi çağırır, eklenti Cortex'e sorar. Sohbette sayfa yoksa adım
beklemeden sürer; varsa, yalnız bakan adımlar dışında, kişiye kart çıkar ve ret adımı durdurur. Kişinin kendi OpenCode
ayarları, eklentileri ve kuralları yerinde kalır. Gerçek OpenCode 1.19.6 ile, sahte bir model sunucusuna karşı denendi:
- `OPENCODE_PERMISSION={"*":"ask"}` elendi: kişinin "yasak" dediği adımı "sor"a çeviriyor.
- Tarayıcı, oturum açılırken değil program başlarken tanıtılır. OpenCode aynı adlı MCP sunucusunu bütün oturumları için
  bir tane tutuyor; aynı anda açılan iki oturum birbirininkini kapattı ("Not connected"). Hangi sohbetin çağırdığını
  eklenti söyler (`_session`).
- Eklentili ilk açılışta OpenCode kendi eklenti paketini bir kez indiriyor. Kasasında Cortex'in OpenCode eklentisi olan
  birinde bu zaten yapılmıştır; sonraki açılış 1 saniye.

*Sormaya bağlanamayan araçta* (Gemini CLI, Qwen Code; eklentisi yüklenmeyen OpenCode) sayfa okunmadan önce sohbet
başına bir kez kart çıkar: araç, sayfadan sonra adımlarını sormayabilir. Gemini CLI ve Qwen Code gerçek programla
denenmedi; protokolün sahte bir aracıyla denendi.

Elle "Sayfayı ekle" OpenCode'da eskisi gibi uyarır; adımlar ardından yine sorulur.

| Araç | Ne yapar | Sorulur mu |
| --- | --- | --- |
| `browser_open(url)` | panelde adresi açar, sayfayı okur | sayfa okunduktan sonra, gidilmemiş bir siteye adresinde veriyle gidiyorsa evet |
| `browser_read(from?)` | sayfanın metni ve denetimleri; her denetime bir ref (`3.12`: okuma 3, öğe 12) | hayır |
| `browser_click(ref)` | öğeye tıklar (görünen kısmının ortasına) | kurala göre |
| `browser_click_point(x, y)` | ekran görüntüsündeki bir noktaya tıklar; kural o noktadaki öğeye bakar | kurala göre |
| `browser_type(ref, text, submit?)` | alana yazar; `submit` ile Enter'a basar | gizli alan ya da formu gönderen Enter ise evet |
| `browser_select(ref, values)` | açılır listeden seçer | hayır |
| `browser_press(key, ref?)` | Enter, Tab, Escape, Ctrl+A… | formu gönderen Enter, mesaj kutusunda Enter ve Enter'lı kısayol evet |
| `browser_scroll`, `browser_back`, `browser_wait` | gezinme | hayır |
| `browser_screenshot()` | panelin görünen kısmı, resim olarak | hayır |
| `browser_images()` | sayfadaki resimler, sayfadaki sırayla | hayır |
| `browser_download(url, name?)` | `İndirilenler/Pyn`'e indirir; program indirmez | `browser_open` ile aynı kural |
| `browser_save_pdf(name)` | sayfayı PDF olarak kaydeder | hayır |
| `save_table(name, columns, rows)` | Excel (`.xlsx`) ya da CSV | hayır |
| `save_report_pdf(name, title, markdown)` | analiz ve tavsiyeyi A4 PDF rapor yapar (betiksiz, ağsız) | hayır |

Sayfada keyfi JavaScript çalıştıran bir araç yoktur. Pyn'in kendi küçük betiği sayfanın göremediği ayrı bir dünyada
çalışır (`pageScript.ts`); girdiler bir insanınki gibi CDP'den gönderilir (`Input.dispatchMouseEvent`,
`Input.insertText`, `Input.dispatchKeyEvent`), çünkü `sendInputEvent` pencerenin önde olmasını ister.

**Kurallar modelin sözüne değil, sayfanın kendisine bakar.** Ana süreç ref'in ne olduğunu DOM'dan bilir: düğmenin
türünü, bulunduğu formu, alanın türünü (`password`, `cc-number`, `one-time-code`).

- **Her zaman sorulur:**
  - formu gönderen tıklama ya da Enter;
  - satın al, öde, gönder, sil, yayımla, onayla, paylaş anlamındaki düğmeler (Türkçe ve İngilizce);
  - başka bir sitenin çerçevesine tıklama (içi okunamaz);
  - şifre, kart ve doğrulama kodu alanlarına yazma. Kart şifreyi göstermez, yalnız uzunluğunu söyler;
  - mesaj kutusunda Enter (aşama 2c). Mesaj kutusu, formun dışında birden çok satırlık bir alandır (textarea ya da
    düzenlenebilir alan): Telegram Web, WhatsApp Web, Slack gibi sohbetlerde Enter form olmadan gönderir. Kart
    gidecek mesajın tamamını ve sayfanın adını yazar; alıcının adı o sırada yanda açık duran sayfanın üstündedir.
    Mesaj kutusundan sonra "Gönder" gibi riskli bir düğmeye tıklanırsa kart kutuda yazılı olanı da gösterir.
- **Sorulmaz:** okumak, gezinmek, seçmek, gönderilmeyen bir alana yazmak, arama kutusuna yazıp aramak.
- **Kart yalnız "Bir kez izin ver" ve "Reddet" sunar.** "Her zaman" yoktur. Reddedilen adım için model "başka yoldan
  deneme, kişiye sor" cevabını alır.
- **Sayfadan veri sızdırma:** sohbete sayfa girdikten sonra, bu sohbette gidilmemiş bir siteye adresinde veri taşıyan
  (sorgu, `#`, uzun yol, kullanıcı adı) her gidiş ve indirme sorulur. DuckDuckGo araması ve `browser_images`'ın
  listelediği resimler bunun dışındadır.

Kart Cortex'in mevcut onay kartıdır. Kart açıkken tıklanacak ya da yazılacak yer sayfada çerçeveli kalır.

## DeskDive'dan alınanlar

[lymvista/DeskDive](https://github.com/lymvista/DeskDive) (`75aff0b`, MIT ya da Apache-2.0) okundu, çalıştırılmadı.
Onay kapısının riskli sözcük listesi (`src/control/gate.rs`) ve tekrar koruması uyarlanarak alındı, Türkçe sözcükler
eklendi. Lisans bildirimi `desktop/licenses/deskdive-MIT.txt`. Alınan fikirler:

- **Kişi önce gelir:**
  - Pyn çalışırken kişi panele tıklar ya da yazarsa Pyn durur ve bekler; şerit "Tarayıcı sende. Pyn seni bekliyor."
    der, "Devam et" ile sürer. Pyn kendi girdisini kısa bir zaman penceresiyle işaretler, gerisi kişinindir.
  - Panelin üstünde "Pyn tarayıcıyı kullanıyor · şu an ne yaptığı · Durdur" şeridi var. Durdur hem adımı hem
    sohbetin cevabını keser. Pyn çalışmaya başlayınca panel kendiliğinden açılır.
- **Eski görüntüye göre iş yapılmaz:** her okuma bir sıra numarası verir; ref'ler o numarayı taşır. Eski bir okumanın
  ref'iyle yapılan adım reddedilir ("sayfa değişti, yeniden oku"). Gizlenmiş ya da üstü kapanmış öğeye tıklanmaz.
- **Tıklamadan önce göstermek:** hedef, sayfanın üstünde kısa bir an çerçevelenir; kart açıkken çerçeve sayfada kalır.
- **Tekrar koruması:** aynı adım art arda dört kez denenirse durdurulur.
- **Karşılaştırma için DeskDive'ın açığı:** onay kapısı yalnız adla tıklamada İngilizce sözcüklere bakıyor;
  koordinatla tıklama, Türkçe düğme ve tek Enter sorulmuyor (`src/control/gate.rs`). Bizim kuralımız bu yüzden DOM'a
  bakar: koordinatla tıklamada da o noktadaki öğeye.

## Dürüst sınırlar

- **Gömülü tarayıcı tam bir tarayıcı değildir:** eklenti yok, şifre yöneticisi yok. Bazı siteler (özellikle Google
  girişi) gömülü tarayıcıya izin vermez.
- **Şirket uygulamaları:** iş ekranlarındaki veriyi (resimdeki gibi) Pyn'e vermek o verinin sohbetteki aracın
  sağlayıcısına (Anthropic, OpenAI, DeepSeek…) gitmesi demek. Şirketin kuralı buna izin vermiyorsa o ekranlar eklenmez.
  Cortex bunu bilemez; karar kişinindir. Yerel model (Ollama) seçiliyse veri bilgisayardan çıkmaz.
- **Bütün masaüstü (Skydive gibi) bu tasarımın dışında.** Gerekirse ayrı bir konu.
- **GET formu:** sayfa okunduktan sonra, saldırgan bir sayfanın kendi GET formuna yazıp aramak sorulmaz; veri o
  sayfanın sitesine gider. Sorulan, başka bir siteye adresinde veriyle gitmektir.
- **Kural yanlış pozitif verebilir:** adında "ödeme" geçen bir bağlantı ("Ödeme yöntemleri hakkında") da sorulur.
  Bu bilerek kabul edildi: sormak, sormamaktan ucuzdur.
- **Telegram'dan birine yazmak kişinin kendi hesabıyla olur.** Cortex'in Telegram botu yalnız onunla eşleşmiş kişiye
  (sahibine) ve onu başlatmış sohbetlere yazabilir; "geçici şifreyi Ayşe'ye gönder" bununla olmaz. Kişi Pyn'in
  tarayıcısında web.telegram.org'a bir kez girer; Pyn sohbeti açar, mesajı yazar, gönderme kartla sorulur. Bot ile
  "raporu bana gönder" ayrı bir iştir: motorda gönderme komutu yok, eklenmedi.
- **Mesaj kutusu sezgiseldir:** form dışındaki her çok satırlı alanda Enter sorulur. Bir yazı düzenleyicide Enter yeni
  satır açar; orada da sorulur (yanlış pozitif, bilerek). Tek satırlık bir giriş kutusunda form olmadan Enter'la
  gönderen bir sohbet uygulaması yakalanmaz; gönder düğmesi adı ("Send", "Gönder") ile yine sorulur.

## Test

- **Birim testleri:**
  - adres kuralı (`file:` ve `javascript:` reddi);
  - kullanıcı aracısının temizlenmesi;
  - sayfa metninin bloğa girmesi;
  - (aşama 2) onay kuralı ve araçlar (`tests/browserAgent.test.ts`):
    - gönderen düğme sorulur; şifre alanı sorulur, kart şifreyi göstermez;
    - Türkçe "Gönder" ve "Siparişi tamamla" sorulur; arama kutusunda Enter sorulmaz;
    - mesaj kutusunda Enter, Ctrl+Enter ve "Gönder" sorulur; yazmak sorulmaz;
    - eski okumanın ref'iyle yapılan tıklama reddedilir; aynı adım dört kez denenince durdurulur;
    - başka bir sohbet tarayıcıyı kullanırken reddedilir; kişi panele dokununca Pyn bekler; Durdur keser;
    - Excel dosyası açılıp CRC'siyle denetlenir; CSV'de formül başı etkisizleştirilir;
  - (aşama 2) Claude Code kanalı (`tests/claudeChat.test.ts`): araçlar `mcp_message` ile gider, sayfa okunduktan
    sonra izinli araçlar `ask` alır, okuma araçları serbest kalır.
- **e2e:**
  - panel yerel bir deneme sayfasını açar;
  - Cortex'in penceresi yine hiçbir yere bağlanmaz;
  - panel `window.cortex`'i görmez;
  - "Sayfayı ekle" sohbete başlık ve adresle düşer;
  - (aşama 2) "Pyn drives the browser": gerçek Chromium'da bir deneme dükkânında arar, geri gider, seçer, resim
    indirir, programı reddeder, sepete gider, şifreyi kartla sorup yazar, siparişi kartla sorar ve reddedilince
    göndermez; Telegram Web gibi bir sohbet sayfasında Enter'la gönderilen mesajı kartla sorar (izin verilen gider),
    "Gönder" düğmesiyle gönderilecek ikinciyi sorar (reddedilen gitmez); sayfayı PDF, tabloyu Excel, raporu PDF kaydeder.
