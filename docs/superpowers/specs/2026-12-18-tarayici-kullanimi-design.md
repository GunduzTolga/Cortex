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
- **Ayrı bir tarayıcı başlatılmaz, dışarıdan kod alınmaz.** Electron'un kendi `WebContentsView`'ı ve kendi CDP
  bağlantısı (`webContents.debugger`) yeter. Cone Browser ve Chrome sürülmez. DeskDive kurulmaz; yalnız birkaç fikri
  alınır (aşağıda), kodu alınmaz.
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
- **İndirme:** aşama 1'de yapılmaz; panel "Bu dosyayı sistem tarayıcısında indir" der.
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

Pyn'in araçları bir MCP sunucusu olarak sohbetteki araca verilir:
- Claude Code'a `--mcp-config` ile.
- Codex'e kendi yapılandırmasıyla; ACP araçlarına (OpenCode, Gemini CLI, Qwen Code) `session/new`'in `mcpServers` alanıyla.

Sunucu küçük bir köprüdür: Cortex'in kendi ikilisi `ELECTRON_RUN_AS_NODE` ile çalıştırır, ana sürece yerel boruyla
bağlanır. Borunun adı rastgeledir, bir oturum anahtarı taşır, TCP portu açılmaz (Cone bağlantısındaki gibi).

| Araç | Ne yapar | Sorulur mu |
| --- | --- | --- |
| `sayfa_oku()` | sayfanın erişilebilirlik ağacı: başlıklar, metin, bağlantılar, düğmeler, alanlar; her öğeye bir ref (`e12`) | hayır |
| `ekran_goruntusu()` | panelin görünen kısmı | hayır |
| `git(url)` / `geri()` / `kaydir(yon)` | gezinme | hayır (yalnız `http:`/`https:`) |
| `tikla(ref)` | öğeye tıklar | kurala göre |
| `yaz(ref, metin)` | alana yazar, göndermez | kurala göre |
| `tus(ad)` | Enter, Tab, Escape… | Enter formu gönderecekse evet |

Sayfada JavaScript çalıştıran bir araç yoktur.

**Kurallar modelin sözüne değil, sayfanın kendisine bakar.** Ana süreç ref'in ne olduğunu DOM'dan bilir: düğmenin
türünü, bulunduğu formu, alanın türünü (`password`, `cc-number`, `one-time-code`).

- **Her zaman sorulur:** formu gönderen tıklama ya da Enter; satın al, öde, gönder, sil, yayımla, onayla, paylaş
  anlamındaki düğmeler (Türkçe ve İngilizce); dosya seçme; başka siteye form gönderme.
- **Hiç yapılmaz:** şifre, kart numarası, güvenlik kodu ve tek kullanımlık kod alanlarına yazmak. Pyn alanı gösterir,
  kişi kendisi yazar.
- **Sorulmaz:** okumak, gezinmek, gönderilmeyen bir alana yazmak, arama kutusuna yazmak.

Kart Cortex'in mevcut onay kartıdır. Kartta, sayfanın resmi üzerinde tıklanacak yer işaretli görünür.

## DeskDive'dan alınan fikirler (kod değil)

[lymvista/DeskDive](https://github.com/lymvista/DeskDive) (`75aff0b`) okundu, çalıştırılmadı. Alınanlar:

- **Kişi önce gelir:**
  - Pyn çalışırken kişi panele tıklar ya da yazarsa Pyn durur ve bekler. Bunu Electron ayırt edebilir: kişinin
    girdisi işletim sisteminden gelir, Pyn'inki CDP'den. Bu ayrım ilk denemede doğrulanacak.
  - Panelin üstünde "Pyn çalışıyor · Dur" şeridi var. Dur bir sonraki adımı keser.
- **Eski görüntüye göre iş yapılmaz:** her `sayfa_oku` bir sıra numarası verir. Bir `tikla`, sayfa o numaradan sonra
  değiştiyse reddedilir ("sayfa değişti, yeniden oku").
- **Tıklamadan önce göstermek:** hedef, sayfanın üstünde kısa bir an çerçevelenir; kart açıksa çerçeve kartın resminde
  de görünür.
- **Tekrar koruması:** aynı adım art arda dört kez denenirse durdurulur.
- **Karşılaştırma için DeskDive'ın açığı:** onay kapısı yalnız adla tıklamada İngilizce sözcüklere bakıyor;
  koordinatla tıklama, Türkçe düğme ve tek Enter sorulmuyor (`src/control/gate.rs`). Bizim kuralımız bu yüzden DOM'a
  bakar.

## Dürüst sınırlar

- **Gömülü tarayıcı tam bir tarayıcı değildir:** eklenti yok, şifre yöneticisi yok. Bazı siteler (özellikle Google
  girişi) gömülü tarayıcıya izin vermez.
- **Şirket uygulamaları:** iş ekranlarındaki veriyi (resimdeki gibi) Pyn'e vermek o verinin sohbetteki aracın
  sağlayıcısına (Anthropic, OpenAI, DeepSeek…) gitmesi demek. Şirketin kuralı buna izin vermiyorsa o ekranlar eklenmez.
  Cortex bunu bilemez; karar kişinindir. Yerel model (Ollama) seçiliyse veri bilgisayardan çıkmaz.
- **Bütün masaüstü (Skydive gibi) bu tasarımın dışında.** Gerekirse ayrı bir konu.

## Test

- **Birim testleri:**
  - adres kuralı (`file:` ve `javascript:` reddi);
  - kullanıcı aracısının temizlenmesi;
  - sayfa metninin bloğa girmesi;
  - (aşama 2) onay kuralı:
    - gönderen düğme sorulur, şifre alanına yazılmaz;
    - Türkçe "Gönder" sorulur;
    - koordinat yok, yalnız ref kullanılır;
    - eski sıra numarasıyla yapılan tıklama reddedilir.
- **e2e:**
  - panel yerel bir deneme sayfasını açar;
  - Cortex'in penceresi yine hiçbir yere bağlanmaz;
  - panel `window.cortex`'i görmez;
  - "Sayfayı ekle" sohbete başlık ve adresle düşer.
