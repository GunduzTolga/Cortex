# Cortex Telefon

Cortex'in Android uygulaması. Kasanın GitHub deposuna bağlanır; bilgisayar ya da sunucu açık olmadan çalışır.
Tasarım: [docs/superpowers/specs/2026-12-10-telefon-github-design.md](../docs/superpowers/specs/2026-12-10-telefon-github-design.md).

## Ne yapar

Beş sekme: **Pyn**, **Kasa**, **Projeler**, **Seni bekleyenler**, **Ayarlar**.

- **Pyn:** OpenCode Go anahtarınla sohbet. Pyn notlarında arayabilir, bir notu okuyabilir, açık görevlerine bakabilir,
  GitHub'daki projelerinin durumunu söyleyebilir ("Cortex ne durumda?"). Masaüstündeki ajan gibi açılış hafızasıyla
  başlar: çekirdek not, kuralların (sabitlenenler önce, tek projeye ait olanlar hariç), son oturum kartları ve açık
  konular. Gelen kutusuna not bırakmak isterse önce sana sorar. Onu düzelttiğinde gelen kutusuna bir "Kural önerisi"
  notu önerir; masaüstündeki ajan onu `Kurallar.md`'ye işler. Pyn küçük renkli bir küre olarak görünür; çalışırken
  nefes alır (telefon az hareket isterse durur).
- **Kasa:** kasanın klasörleri, Obsidian'daki Ananas temasının ikonları ve sade adlarıyla (Gelen Kutusu,
  Projeler, Bilgi…); klasörler tek tek açılır. Telefondaki notlarda Türkçe arama (ı/i, ş/s… aynı sayılır, ek almış
  sözcük de bulunur; motorun eşanlam gruplarıyla "ne kadar para istemiştik" fiyat geçen notu bulur). Not masaüstündeki
  gibi okunur: özellikler kutusu, etiketler, onay kutuları, callout'lar; `[[bağlantı]]`lar dokununca açılır.
- **Projeler:** Cortex Kasa uygulamasının gördüğü GitHub depoları (kasanın deposu hariç), en son gönderilen
  üstte. Kökünde (ya da `docs/` altında) `YOL-HARITASI.md` veya `ROADMAP.md` olan proje yüzdesini ve sıradaki işini
  listede gösterir; dosya bilgisayardaki `beyin.py yol-haritasi` ile aynı kurallarla okunur. Birine dokununca: yol
  haritası (sırada ne var, aşamalar, bekleyenler, açık sorunlar), her iş akışının son CI koşusu, son sürüm ve kurulum
  dosyaları, açık PR'lar, açık konular, son commitler. Satıra
  dokununca GitHub'da açılır. Kod yazmak için değil, projelerin nerede durduğunu görmek için.
- **Seni bekleyenler:** önce senin açık görevlerin (gecikmiş, bugün, yakında, tarihsiz; tarihi olan görev için o gün
  saat 09.00'da bildirim gelir, bugünkü ve gecikmiş görev sayısı sekmenin üstünde görünür). Sahibi bir yapay zekâ aracı
  olan görevler (`owner: claude-code`, `pyn`…) altında, kapalı bir başlıkta durur: onlar seni beklemez. Göreve dokununca
  altında **Bitti**, **Ertele** ve **İptal** çıkar; değişiklik hemen GitHub'a yazılır, birkaç saniye geri alınabilir.
  Pyn'e "şunu bitirdim" ya da "haftaya ertele" demek de olur; o da önce sana sorar. Altta gelen kutusunda
  ayıklanmayı bekleyen kartlar: her birinde kimin yazdığı (Pyn, hızlı not, Claude Code, Codex…), ne zamandır
  beklediği ve kural önerisiyse bir işaret. En eski kart üç günü geçtiyse uyarır: kartları ayıklayan ajan (sunucu ya
  da masaüstü) çalışmıyor olabilir. Telefon kartı ayıklamaz, silmez; yalnız gösterir.
- **Hızlı not (+):** gelen kutusuna (`📥 000-Inbox/Yakala/`) masaüstünün Yakala kartıyla aynı biçimde yeni bir not.
  Sesli not için klavyenin mikrofonu yazı alanına dikte eder.

Görünüş masaüstününki: kâğıt ve mürekkep, Pinea sarısı, başlıklarda Fraunces, etiketlerde JetBrains Mono. Telefon koyu
temadaysa uygulama da koyu açılır. Uygulama ikonu Android'in temalı ikonlarında tek renk görünür.

## Ne yapmaz

- **Özel notları almaz:** `visibility: private`, `gizli: evet` ya da `gizli`/`private` etiketli bir not telefona
  hiç gelmez: ne metni, ne başlığı. Pyn'e ve modele de gitmez. Tanınmayan ya da birbiriyle çelişen `visibility` değerleri de özel sayılır; kural motorunkiyle birebir aynı.
- **Anahtarı modele vermez:** Pyn'in araçlarından modele giden not metni, arama parçası ve görev alanlarındaki
  tanınan anahtar biçimleri (GitHub, OpenAI, AWS, özel anahtar…) önce `[REDACTED]` olur; motorun MCP'de yaptığı gibi.
- **Not metni değiştirmez, silmez:** telefon gelen kutusuna yeni dosya açar ve bir görevin yalnız durumunu ve tarihini
  değiştirir. Görev başka bir cihazda değiştiyse GitHub yazmayı reddeder: üstüne yazılmaz, telefon yenilenir. Kanıtla
  kapanan görevler (`completion_contract: strict`) telefonda bitirilemez.
- **Projelerinin APK'larını kurar:** Projeler'de son sürümdeki APK'nın yanında **Kur** ya da **Güncelle**; dosya GitHub'ın
  özetiyle doğrulanır, Android her kurulumda sorar. APK hep aynı anahtarla imzalı olmalı.
- **Projelere yazmaz:** Projeler ekranı ve Pyn'in proje araçları GitHub'a yalnız okuma isteği gönderir. Pyn bir
  projenin kod dosyalarını okumaz; durumunu ve README'sini görür. GitHub'dan gelen metin (konu başlığı, commit
  mesajı) maskelenir ve modele "dışarıdan gelen veri" olarak çitli gider. Cortex Kasa'nın Contents izni yazmalıdır
  (kasaya not açmak için): uygulama bir projeye hiç yazmaz, ama telefondaki giriş jetonu erişim verdiğin depolara
  yazabilir. Yalnız takip edeceğin depoları seçmek bu yüzden daha sıkıdır.
- **Yedeğe vermez:** Android yedeği kapalı. Telefondaki notlar ve anahtarlar Google'ın yedeğine gitmez.

## Kurulum

1. GitHub'da depo sayfasının **Actions › mobile** bölümünden son başarılı koşuyu aç. **cortex-telefon-apk**
   yapıtını indir, içindeki `.apk`'yı telefona at ve aç. Android "bilinmeyen kaynak" izni ister.
2. Uygulamada **GitHub ile bağlan**'a bas. Giriş kodun ekranda görünür. **Kodu kopyala ve GitHub'ı aç**'a bas:
   kod kopyalanır, GitHub açılır. GitHub'da ilk kutuya uzun basıp **Yapıştır**, sonra **Continue** ve **Authorize**.
   Cortex'e geri dön; giriş kendiliğinden tamamlanır. Masaüstündeki "GitHub ile bağlan"ın kullandığı uygulama
   aynısıdır. Tarayıcıdayken telefon uygulamanın internetini kesse ya da uygulamayı kapatsa da giriş kaybolmaz:
   uygulamaya dönünce kaldığı yerden sürer.
3. Kasanın deposunu seç: Cortex kasası olan depo yeşil kalkanla en üstte durur, boş depolar seçilemez.
   Depo listede yoksa **GitHub'da hangi depoları görsün**'e bas, açılan sayfada **Only select repositories**
   altında kasanın deposunu ekle, **Save**'e bas, sonra uygulamada **Yenile**. Yanlış depo seçildiyse
   **Ayarlar › Depoyu değiştir** listeye geri götürür.
4. İlk eşitleme notları indirir. Sonra Pyn için **Ayarlar › Pyn: OpenCode Go**'ya anahtarını gir. Model,
   **Pyn'in modeli**'ne dokununca açılan listeden seçilir; listede olmayan bir ad da yazılabilir.
5. **Projeler** için Cortex Kasa'ya iki şey verilir. Bir kez, github.com'da:
   - **İzinler:** **Settings › Developer settings › GitHub Apps › Cortex Kasa › Permissions & events** ›
     **Repository permissions**: **Actions**, **Issues** ve **Pull requests** için **Read-only**, sonra
     **Save changes**. GitHub yeni izinleri kurulumuna sorar: **Settings › Applications › Installed GitHub Apps ›
     Cortex Kasa**'da **Review request › Accept new permissions**.
   - **Depolar:** aynı kurulum sayfasında **Repository access**'e takip edeceğin depoları ekle (ya da
     **All repositories**), **Save**.

   Sonra uygulamada **Projeler › Yenile**. İzin verilmemiş bölüm hata vermez: proje sayfası hangi iznin eksik
   olduğunu söyler.

### Güncelleme

**Uygulamanın içinden:** Her Cortex yayınına telefonun imzalı APK'sı da konur. Uygulama açılışta (en çok altı saatte
bir) yeni sürüme bakar ve üstte **Güncelle** kartını gösterir; **Ayarlar › Güncellemeyi denetle** hemen bakar. İlk
seferinde Android, Cortex'in kurulum başlatmasına izin ister. Her kurulumu Android ayrıca sorar. Uygulama yalnız bu
deponun yayınlarındaki, özeti GitHub'ınkiyle tutan, aynı anahtarla imzalı ve daha yeni APK'yı kurdurur.

Bunun için imza anahtarı gerekir (aşağıda). Anahtar eklenene kadar yayınlarda APK olmaz.

CI'ın hata ayıklama APK'sı (`…-debug.apk`) her koşunun kendi anahtarıyla imzalanır. Bu yüzden yenisi eskisinin üstüne
kurulmaz: önce uygulamayı kaldır, sonra yenisini kur. Giriş ve ilk eşitleme yeniden yapılır; kasaya bir şey olmaz.

Kendi imza anahtarını bir kez eklersen CI imzalı bir APK da yapar (adında `debug` geçmez) ve bunlar birbirinin üstüne
kurulur. Ücretsizdir ve Java istemez. Windows'ta:

1. Başlat'a **PowerShell** yaz, aç ve şunu yapıştır:
   `irm https://raw.githubusercontent.com/GunduzTolga/Cortex/main/mobile/scripts/imza-anahtari.ps1 | iex`
2. Betik anahtarı yapar ve parolasını gösterir: parolayı parola yöneticine kaydet.
3. GitHub'ın sır sayfası açılır. Betik önce adı, sonra değeri panoya koyar: Name'e yapıştır, Enter'a bas, Secret'a
   yapıştır, **Add secret**'a bas. İki sır için aynısını yap.
4. Bir sonraki Cortex yayınında `Cortex-Telefon-….apk` de olur. Beklemeden denemek için: Actions → **mobile** →
   **Run workflow**.
5. Telefondaki uygulamayı son bir kez kaldırıp bunu kur. Sonrakiler uygulamanın içinden gelir.

| Sır | İçerik |
| --- | --- |
| `CORTEX_KEYSTORE_BASE64` | Anahtar dosyası (`.pfx`, `.p12` ya da `.jks`), base64 |
| `CORTEX_KEYSTORE_PASSWORD` | Dosyanın parolası |
| `CORTEX_KEY_ALIAS`, `CORTEX_KEY_PASSWORD` | Gerekmez. Dosyada birden çok anahtar varsa ya da anahtarın parolası ayrıysa |

- Anahtar `Belgeler\Cortex-imza\cortex-imza.pfx` dosyasındadır. Dosyayı ve parolayı yedekle. Kaybolursa yeni bir anahtar
  yapılır ve uygulama bir kez daha kaldırılıp kurulur.
- Betiği yeniden çalıştırmak yeni anahtar yapmaz; parolayı sorar ve aynı iki sırrı yeniden verir.
- Depo herkese açık olduğu için anahtar hiçbir zaman depoya konmaz. Pull request koşuları sırları görmez.
- `Belgeler` OneDrive ile eşitleniyorsa dosya oraya da gider; parola olmadan açılmaz.

## Geliştirme

Node 24 (Capacitor'ın komut satırı aracı ister), APK için JDK 21 ve Android SDK.

| Komut | Ne yapar |
| --- | --- |
| `npm ci` | Bağımlılıklar |
| `npm run dev` | Tarayıcıda geliştirme. GitHub girişi tarayıcıda çalışmaz (GitHub'ın giriş uçları CORS vermez); telefonda Capacitor'ın yerel HTTP'si kullanılır |
| `npm run typecheck` | Tip denetimi |
| `npm test` | Birim testleri: ön bilgi ve özel not kuralı, Yakala kartı, arama, görevler, hatırlatmalar, sır maskesi, Markdown güvenliği, projeler, Pyn'in araçları (esbuild + `node:test`, masaüstündeki gibi) |
| `npm run build` | Web uygulaması (`dist/`) |
| `npm run android` | Derleyip Android projesine kopyalar (`npx cap sync android`); sonra `cd android && ./gradlew assembleDebug` |

CI: `.github/workflows/mobile.yml`. `mobile/` değişince her dalda çalışır; APK'yı iki hafta saklar. Yayınlanan APK'yı
`.github/workflows/release.yml` (`telefon`) yapar.

Uygulama değişince `package.json`'daki sürüm de yükselir (`npm version --no-git-tag-version 0.6.1`): telefon daha yüksek bir
sürüm arar. CI, sürümü yükseltilmemiş bir değişikliği PR'da durdurur.

### Klasörler

```
mobile/
├── src/lib/     GitHub, kasa önbelleği, ön bilgi, arama, klasörler, görevler, hatırlatmalar, Yakala kartı, sır maskesi, Pyn
├── src/ui/      Ekranlar: giriş, Pyn, notlar, not, görevler, hızlı not, ayarlar, model seçimi; temanın ikonları
├── tests/       Birim testleri
└── android/     Capacitor'ın Android projesi (simgeler Pyn logosundan)
```
